<script>
  /**
   * The plan: the ground seen from above, the eye in the middle, the photo's centre line straight up,
   * its near ground stretched so the road under the feet and a tower a kilometre off read at once
   * (`lib/landmarks/planScale.js`), rings at round distances, bearings true. Everything round the eye can
   * be drawn here, behind included, with the photo's tools: a point, a line, an outline. What is drawn on
   * the photo lands here through the camera, live.
   *
   * A clue clicked on the photo is a ray at its bearing, widened by what the lens leaves unsure, its band
   * a piece of ring along it; its dot slides along its own ray and snaps to the band it is let go in.
   * A drawn clue is picked by a press and moved by a drag; its corners drag one by one, a corner is added by
   * dragging the ghost between two and taken away by a double click on it, and a double click on the clue
   * asks what it is (ItemPicker), as on the photo; the handle past
   * its far side pushes it farther or nearer along its rays (its bearings stay), the one beside it turns
   * it about the eye, and the soft halo round it, how loosely it is held, drags wider or tighter by its
   * two small handles. The arrows do the same from the keyboard.
   *
   * The plan frames what is drawn until the wheel or a drag moves it; Fit frames it again. A knob dragged
   * says the distance under the pointer in true metres. Under it, how the photo was taken (CameraRow) and
   * the clue picked.
   *
   * The scale ground lays faint real imagery under the plan at true scale, the plan's stretch let go while
   * it shows (it would lie about sizes), with gauges near the eye: a car, a house, a road, a pitch. It is a
   * sizing aid only, centred on the area's middle and moved or turned anywhere: it moves no clue
   * (`lib/landmarks/scaleGround.js`).
   */
  import Icon from '../../components/Icon.svelte';
  import KindPicker from './KindPicker.svelte';
  import ItemPicker from './ItemPicker.svelte';
  import CameraRow from './CameraRow.svelte';
  import DrawClueBar from './DrawClueBar.svelte';
  import { alongRay, BANDS, bearingText, clueAngles, clueDirection, clueMetres, isDrawn, kindOf, pointAt, roughDistance, sideOf, snapped } from '../../lib/landmarks/clues.js';
  import { bearingOfPoint, centroidOf, cleanGive, floorOf, GIVE_BOUNDS, giveSent, haloPieces, ringText, turnBetween } from '../../lib/landmarks/draw.js';
  import { densify, fitScale as fitted, fromOffset, linearScale, metresPerPixel, pxPerMetre, radial, ringLabels, ringsFor, toOffset, unradial } from '../../lib/landmarks/planScale.js';
  import { cleanTurn, GAUGES, GAUGES_ON, groundTiles } from '../../lib/landmarks/scaleGround.js';
  import { moveShape, moveVertex, pushShape, turnShape } from '../../lib/landmarks/sketch/edit.js';
  import { findJunctions, roadBand } from '../../lib/landmarks/sketch/line.js';
  import { kindForTag } from '../../lib/landmarks/tags.js';
  import { namedOf } from '../../lib/landmarks/named.js';
  import { CORNER_ROOM, CORNER_TITLE, doubleClickOn, GHOST_ROOM, GHOST_TITLE, pressedOn, recentPress, sideMiddle, withCorner, withoutCorner } from '../../lib/landmarks/corners.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to swap the plan with the photo, and whether it stands in the photo's place. */
    onswap = null,
    swapped = false,
    /** Where the scale ground is read from, `{ lat, lon }`: the area's middle, else the last one's, else the map's. */
    groundAt = null,
  } = $props();

  const RAD = Math.PI / 180;
  const CLICK_PX = 4;
  const CLOSE_PX = 10;
  /** The least and the most the plan frames, metres from the eye to its nearer edge, and what it frames empty. */
  const FRAME_MIN = 40;
  const FRAME_EMPTY = 120;
  const FRAME_MAX = 16_000;
  /** A clicked clue's dot frames the plan no farther than this, metres: a far band would shrink the rest to a dot. */
  const FRAME_CLICK = 1500;

  let field = $state();
  let outerWidth = $state(0);
  let outerHeight = $state(0);
  let width = $state(0);
  let height = $state(0);
  /** The plan's scale (`lib/landmarks/planScale.js`), once the wheel or a drag set it; null while the plan frames what is drawn. */
  let scale = $state.raw(null);
  /** The eye off the middle, pixels, once dragged. */
  let pan = $state({ x: 0, y: 0 });
  /** The scale held while a press is under way, so the plan does not reframe under the hand. */
  let heldScale = $state.raw(null);
  /** The eye held where it stood while a press is under way: a shape dragged behind it must not move it. */
  let heldEye = $state.raw(null);
  let press = null;
  /** A clicked clue's dot in the hand: `{ id, metres }`. */
  let sliding = $state(null);
  /** A stroke being dragged, metres. */
  let stroke = $state.raw([]);
  /** A stroke being clicked corner by corner: `{ form, points }`, metres. */
  let clicking = $state.raw(null);
  let hover = $state.raw(null);
  /** What a handle in the hand says, beside the pointer: `{ x, y, text }`. */
  let saying = $state(null);
  /** The kind picker: `{ x, y, at? }` for a new point, `{ x, y, change }` to change one. */
  let asking = $state(null);

  // -- the scale ground ---------------------------------------------------------------------------

  /** How far the plan frames the ground at true scale, metres: near enough for the gauges to size a house by. */
  const GROUND_REACH = 120;
  /** Whether real imagery lies under the plan at true scale. */
  let groundOn = $state(false);
  /** Where the ground's middle sits in the plan, metres, and the bearing the plan's ahead faces on it. */
  let groundOffset = $state.raw([0, 0]);
  let groundTurn = $state(0);
  /** A drag moves the ground rather than the plan, and the wheel turns it. */
  let movingGround = $state(false);
  /** The gauges shown near the eye. */
  let gauges = $state.raw([...GAUGES_ON]);

  function toggleGround() {
    groundOn = !groundOn;
    if (!groundOn) movingGround = false;
    // the plan reframes at the scale it now shows: true, or stretched
    fitAgain();
  }
  const turnGround = (by) => (groundTurn = cleanTurn(groundTurn + by));
  const toggleGauge = (id) => (gauges = gauges.includes(id) ? gauges.filter((one) => one !== id) : [...gauges, id]);

  const tool = $derived(search.tool === 'horizon' ? null : search.tool);
  const fov = $derived(search.fov);

  // -- the frame -----------------------------------------------------------------------------

  /** Where a clicked clue points and what it spans. */
  function rayOf(clue) {
    const direction = clueDirection(clue, fov);
    const side = clue.side ? sideOf(clue.side) : null;
    const slack = side ? 0 : clueAngles(clue.click?.u ?? 0.5, fov).slack;
    return { direction, span: side ? side.wedge : [direction - slack, direction + slack] };
  }

  /** Each clue as the plan draws it. */
  const items = $derived(
    search.clues.map((clue, index) => {
      const kind = kindOf(clue.kind);
      const base = { clue, kind, n: index + 1 };
      if (!isDrawn(clue)) {
        const ray = rayOf(clue);
        const metres = sliding?.id === clue.id ? sliding.metres : clueMetres(clue);
        return { ...base, click: true, ...ray, metres, extra: clue.shape ?? null };
      }
      const shape = search.shapeOf(clue);
      const floor = floorOf(clue, search.view);
      return { ...base, click: false, shape, form: shape?.kind ?? clue.form, points: shape?.points ?? [], width: shape?.width ?? 0, give: giveSent(clue.give, floor), floor };
    })
  );

  /** How far the plan must reach to hold what is drawn, metres: the near ground is stretched, so the far never hides it. */
  const reach = $derived.by(() => {
    let most = 0;
    for (const one of items) {
      if (one.click) most = Math.max(most, Math.min(FRAME_CLICK, one.metres));
      else for (const [x, y] of one.points) most = Math.max(most, Math.hypot(x, y));
    }
    if (!items.length) return FRAME_EMPTY;
    return Math.min(FRAME_MAX, Math.max(FRAME_MIN, most * 1.18));
  });
  /** Whether anything is drawn or pointed behind the eye: then the eye stands in the middle, else low, the room ahead. */
  const behind = $derived(
    !items.length ||
      items.some((one) => (one.click ? one.clue.side === 'behind' || Math.abs(one.direction) > 90 : one.points.some(([, y]) => y < -2)))
  );
  /** Where the eye stands while the plan frames itself: low in the field when all is ahead. */
  const home = $derived({ x: width / 2, y: behind ? height / 2 : height * 0.8 });
  const fitPx = $derived(Math.max(10, behind ? Math.min(width, height) / 2 - 22 : Math.min(home.y - 24, width / 2 - 24)));
  // on the scale ground, true scale: the stretch would lie about the sizes it is there to show
  const fitScale = $derived(groundOn ? linearScale(fitPx / Math.min(reach, GROUND_REACH)) : fitted(reach, fitPx));
  /** The scale on show: `{ k, knee }`, a point `r` metres off standing `k · ln(1 + r / knee)` pixels from the eye. */
  const sc = $derived(scale ?? heldScale ?? fitScale);
  const eye = $derived(scale === null ? (heldEye ?? home) : { x: width / 2 + pan.x, y: height / 2 + pan.y });
  const toPx = (point) => {
    const o = toOffset(point, sc);
    return { x: eye.x + o.x, y: eye.y + o.y };
  };
  const fromPx = ({ x, y }) => fromOffset({ x: x - eye.x, y: y - eye.y }, sc);
  /** A shape as the plan draws it: its sides bent as the stretch bends them. */
  const warp = (points, closed = false) => densify(points, sc, { closed }).map(toPx);
  /** The farthest the field shows from the eye: pixels, and metres. */
  const cornerPx = $derived(Math.max(...[[0, 0], [width, 0], [0, height], [width, height]].map(([x, y]) => Math.hypot(x - eye.x, y - eye.y))));
  const farthest = $derived(unradial(cornerPx, sc));

  /** The ground's tiles on show, and the gauges as the plan draws them. */
  const tiles = $derived(
    groundOn && groundAt ? groundTiles({ centre: groundAt, offset: groundOffset, turn: groundTurn, pxPerMetre: pxPerMetre(sc), eye, width, height }) : []
  );
  const gaugesShown = $derived(groundOn ? GAUGES.filter((one) => gauges.includes(one.id)) : []);

  const fmt = (n) => n.toFixed(1);
  const path = (pts) => pts.map((p) => `${fmt(p.x)},${fmt(p.y)}`).join(' ');

  /** A piece of ring between two distances and two bearings, as an SVG path. */
  function sector(r0, r1, a0, a1) {
    const steps = Math.max(2, Math.ceil(Math.abs(a1 - a0) / 4));
    const outer = [];
    const inner = [];
    for (let i = 0; i <= steps; i += 1) {
      const a = a0 + ((a1 - a0) * i) / steps;
      const o = pointAt(a, r1);
      outer.push(toPx([o.x, o.y]));
      const n = pointAt(a, r0);
      inner.push(toPx([n.x, n.y]));
    }
    const ring = [...outer, ...inner.reverse()];
    return `M${ring.map((p) => `${fmt(p.x)},${fmt(p.y)}`).join('L')}Z`;
  }
  const at = (direction, metres) => {
    const p = pointAt(direction, metres);
    return toPx([p.x, p.y]);
  };

  /** Rings at round distances, 10, 30, 100 m…, and the few labels that fit without touching. */
  const rings = $derived(width > 0 && height > 0 ? ringsFor(sc, { maxPx: cornerPx }) : []);
  const ringSays = $derived(ringLabels(rings, { eye, width, height, text: ringText }));
  const fovHalf = $derived({ min: Math.min(fov.min, 359) / 2, max: Math.min(fov.max, 359) / 2 });

  /**
   * Where drawn lines of one kind (and tag) meet, as the engine reads them (score.py `_joints_of`, sketch
   * `findJunctions`): a T, a Y, a crossroads, each one the map must hold there. Two lines joined end to end
   * are one line bending, and no junction.
   */
  const JUNCTION_MARK = { T: 'T', Y: 'Y', cross: '+' };
  const JUNCTION_SAY = { T: 'A T junction: the map must have one here', Y: 'A Y junction: the map must have one here', cross: 'A crossroads: the map must have one here' };
  const junctions = $derived.by(() => {
    const lines = items.filter((one) => !one.click && !one.clue.off && one.clue.seen !== false && one.form === 'line' && one.points.length >= 2);
    const groups = new Map();
    for (const one of lines) {
      const key = `${one.clue.kind}|${one.clue.tag ?? ''}`;
      groups.set(key, [...(groups.get(key) ?? []), one]);
    }
    return [...groups.values()]
      .filter((same) => same.length >= 2)
      .flatMap((same) => findJunctions(same.map((one) => one.points)).junctions)
      .filter((junction) => junction.kind !== 'end');
  });

  // -- the clue picked ---------------------------------------------------------------------------

  const focused = $derived(items.find((one) => one.clue.id === search.focus) ?? null);

  /** The handles about the drawn clue picked: push, turn and its give. */
  const handles = $derived.by(() => {
    const one = focused;
    if (!one || one.click || !one.points.length || one.form === 'point' && Math.hypot(...one.points[0]) < 0.5) return null;
    const [cx, cy] = centroidOf(one.points);
    const rc = Math.max(0.5, Math.hypot(cx, cy));
    const bc = bearingOfPoint([cx, cy]);
    const radii = one.points.map(([x, y]) => Math.hypot(x, y));
    const rmax = Math.max(...radii);
    const turns = one.points.map((p) => turnBetween(bc, bearingOfPoint(p)));
    const left = Math.min(0, ...turns);
    const right = Math.max(0, ...turns);
    const g = one.give;
    const far = Math.max(rmax * g.distance, rmax + g.metres);
    const side = Math.max(g.angle, Math.atan2(g.metres, rc) / RAD);
    const push = toPx([0, 0]);
    const tip = at(bc, rmax);
    const away = Math.hypot(tip.x - push.x, tip.y - push.y) || 1;
    return {
      bc,
      rc,
      rmax,
      push: { x: tip.x + ((tip.x - push.x) / away) * 24, y: tip.y + ((tip.y - push.y) / away) * 24 },
      turn: at(bc + left - Math.max(4, (26 / Math.max(1, radial(rc, sc))) / RAD), rc),
      far: at(bc, far),
      side: at(bc + right + side, rc),
      sideTurn: right,
    };
  });

  // -- the hand -------------------------------------------------------------------------------

  function local(event) {
    const bounds = field.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  }

  /** The plan held still: framed by hand from now on, where it stands. */
  function holdFrame() {
    if (scale !== null) return;
    // held where it stands: the eye kept where the frame had put it
    pan = { x: eye.x - width / 2, y: eye.y - height / 2 };
    scale = sc;
  }

  function fitAgain() {
    scale = null;
    pan = { x: 0, y: 0 };
  }

  function zoomBy(factor, about = { x: width / 2, y: height / 2 }) {
    holdFrame();
    const half = Math.max(10, Math.min(width, height) / 2);
    const { k, knee } = scale;
    // between 8 m and 40 km from the eye to the field's nearer edge
    const next = Math.min(half / Math.log1p(8 / knee), Math.max(half / Math.log1p(40_000 / knee), k * factor));
    const grown = next / k;
    const was = eye;
    scale = { k: next, knee };
    // the stretch grows the same about the eye everywhere: the point under the pointer stays under it
    pan = { x: about.x - grown * (about.x - was.x) - width / 2, y: about.y - grown * (about.y - was.y) - height / 2 };
  }

  function onWheel(event) {
    if (event.target?.closest?.('button, input, .lm-picker, .lm-ground-bar')) return;
    event.preventDefault();
    if (movingGround) return void turnGround(Math.sign(event.deltaY || event.deltaX) * 3);
    const unit = event.deltaMode === 1 ? 0.05 : event.ctrlKey ? 0.01 : 0.0015;
    zoomBy(Math.exp(-(event.deltaY || event.deltaX) * unit), local(event));
  }

  const clueById = (id) => search.clues.find((clue) => clue.id === id) ?? null;
  const pointsOf = (id) => items.find((one) => one.clue.id === id)?.points ?? [];

  function onPointerDown(event) {
    if (event.button > 1 || event.target?.closest?.('button, input, .lm-picker, .lm-plan-corner, .lm-ground-bar')) return;
    event.preventDefault();
    field.focus?.({ preventScroll: true });
    field.setPointerCapture?.(event.pointerId);
    const here = local(event);
    const p = fromPx(here);
    asking = null;
    // what a double click is about: the browser may aim it at the field holding the pointer
    lastPress = clicking ? null : pressedOn(event.target);
    if (event.button === 1) {
      holdFrame();
      press = { pan: true, from: here, start: { ...pan }, moved: false };
      return;
    }
    heldScale = sc;
    heldEye = eye;
    if (movingGround) {
      press = { ground: true, from: here, start: groundOffset, moved: false };
      return;
    }
    const handle = event.target?.closest?.('[data-handle]');
    if (handle && focused && handle.getAttribute('data-handle') === 'ghost') {
      // a corner put where the ghost stood, then dragged: one edit
      const after = Number(handle.getAttribute('data-index'));
      search.beginGesture();
      const points = withCorner(focused.points, after, p);
      search.reshape(focused.clue.id, points);
      press = { handle: 'corner', id: focused.clue.id, index: after + 1, from: here, origin: p, points, give: cleanGive(focused.clue.give), moved: false };
      return;
    }
    if (handle && focused) {
      const kind = handle.getAttribute('data-handle');
      search.beginGesture();
      press = { handle: kind, id: focused.clue.id, index: Number(handle.getAttribute('data-index')), from: here, origin: p, points: focused.points, give: cleanGive(focused.clue.give), moved: false };
      return;
    }
    const target = clicking ? null : event.target?.closest?.('[data-clue]');
    if (target) {
      const id = target.getAttribute('data-clue');
      search.setFocus(id);
      const clue = clueById(id);
      if (clue && !isDrawn(clue) && target.hasAttribute('data-dot')) {
        press = { slide: id, from: here, moved: false };
        sliding = { id, metres: clueMetres(clue) };
      } else if (clue && isDrawn(clue)) {
        search.beginGesture();
        press = { move: id, from: here, origin: p, points: pointsOf(id), moved: false };
      }
      return;
    }
    if (clicking) {
      press = { corner: true, from: here };
      return;
    }
    if (tool === 'line' || tool === 'outline') {
      press = { draw: tool === 'line' ? 'line' : 'polygon', from: here, moved: false };
      stroke = [p];
      return;
    }
    if (tool === 'point') {
      press = { point: true, from: here, at: p };
      return;
    }
    press = { pan: true, from: here, start: { ...pan }, moved: false, blank: true };
  }

  function onPointerMove(event) {
    const here = local(event);
    const p = fromPx(here);
    hover = clicking ? p : null;
    if (!press) return;
    const dx = here.x - press.from.x;
    const dy = here.y - press.from.y;
    if (!press.moved && Math.hypot(dx, dy) < CLICK_PX) return;
    press.moved = true;
    if (press.ground) {
      // the ground follows the hand, metres at the plan's true scale; no clue moves
      const per = pxPerMetre(sc);
      groundOffset = [press.start[0] + dx / per, press.start[1] - dy / per];
      return;
    }
    if (press.handle) return void dragHandle(p, here);
    if (press.slide) {
      const one = items.find((c) => c.clue.id === press.slide);
      if (!one) return;
      sliding = { id: press.slide, metres: alongRay({ x: p[0], y: p[1] }, one.direction) };
      saying = { ...here, text: roughDistance(sliding.metres, units) };
      return;
    }
    if (press.move) {
      search.reshape(press.move, moveShape({ points: press.points }, [p[0] - press.origin[0], p[1] - press.origin[1]]).points);
      return;
    }
    if (press.draw) {
      stroke = [...stroke, p];
      return;
    }
    if (press.pan) {
      if (press.blank && !press.started) {
        holdFrame();
        press.started = true;
        press.start = { ...pan };
      }
      pan = { x: press.start.x + dx, y: press.start.y + dy };
    }
  }

  /** A handle dragged: a corner, the push, the turn, or the give's two. */
  function dragHandle(p, here) {
    const { handle, id, points } = press;
    const one = items.find((c) => c.clue.id === id);
    if (!one) return;
    const h = handles;
    if (handle === 'corner') {
      search.reshape(id, moveVertex({ points }, press.index, p).points);
      return;
    }
    const startC = centroidOf(points);
    const bc = bearingOfPoint(startC);
    const along = (q) => q[0] * Math.sin(bc * RAD) + q[1] * Math.cos(bc * RAD);
    if (handle === 'push') {
      const pushedTo = pushShape({ points }, Math.max(1e-3, along(p)) / Math.max(1, along(press.origin))).points;
      search.reshape(id, pushedTo);
      saying = { ...here, text: roughDistance(Math.hypot(...centroidOf(pushedTo)), units) };
      return;
    }
    if (handle === 'turn') {
      const turn = turnBetween(bearingOfPoint(press.origin), bearingOfPoint(p));
      search.reshape(id, turnShape({ points }, turn).points);
      saying = { ...here, text: Math.round(turn) === 0 ? 'as drawn' : bearingText(turn).replace('left', 'to the left').replace('right', 'to the right') };
      return;
    }
    if (handle === 'give-far') {
      const rmax = Math.max(1, ...points.map(([x, y]) => Math.hypot(x, y)));
      const [low, high] = GIVE_BOUNDS.distance;
      const k = Math.round(Math.min(high, Math.max(low + 0.1, along(p) / rmax)) * 10) / 10;
      search.updateClue(id, { give: { ...press.give, distance: k } });
      const floor = one.floor?.distance ?? 0;
      saying = { ...here, text: floor > k ? `×${floor.toFixed(1)}: at best, from this photo` : `×${k.toFixed(1)} each way` };
      return;
    }
    if (handle === 'give-side') {
      const [, high] = GIVE_BOUNDS.angle;
      const edge = bc + (h?.sideTurn ?? 0);
      const angle = Math.round(Math.min(high, Math.max(1, Math.abs(turnBetween(edge, bearingOfPoint(p))))));
      search.updateClue(id, { give: { ...press.give, angle } });
      const floor = Math.round(one.floor?.angle ?? 0);
      saying = { ...here, text: floor > angle ? `±${floor}°: at best, from this photo` : `±${angle}°` };
    }
  }

  function onPointerUp(event) {
    const was = press;
    press = null;
    saying = null;
    heldScale = null;
    heldEye = null;
    if (!was) return;
    const here = local(event);
    const p = fromPx(here);
    if (was.handle || was.move) {
      search.endGesture();
      return;
    }
    if (was.slide) {
      const now = sliding;
      sliding = null;
      if (was.moved && now) search.updateClue(now.id, snapped(now.metres));
      return;
    }
    if (was.corner) return void addCorner(p, here, event.altKey);
    if (was.draw) {
      const drawn = stroke;
      stroke = [];
      if (!was.moved) {
        clicking = { form: was.draw, points: [p] };
        hover = p;
        return;
      }
      if (drawn.length >= 2) search.addDrawn({ how: 'plan', form: was.draw, stroke: drawn, tidy: !event.altKey, tolerance: shiver(drawn) });
      return;
    }
    if (was.point) {
      asking = { x: here.x, y: here.y + 30, at: was.at };
      return;
    }
    if (was.pan && was.blank && !was.moved) search.setFocus(null);
  }

  /** The hand's shiver at the plan's scale where a stroke runs, metres: two pixels there, so it is tidied as drawn at any zoom. */
  function shiver(points) {
    const far = points.map(([x, y]) => Math.hypot(x, y)).sort((a, b) => a - b);
    return 2 * metresPerPixel(far[Math.floor(far.length / 2)] ?? 0, sc);
  }

  function addCorner(p, here, alt) {
    const now = clicking;
    if (!now) return;
    const first = toPx(now.points[0]);
    if (now.form === 'polygon' && now.points.length >= 3 && Math.hypot(first.x - here.x, first.y - here.y) <= CLOSE_PX) return void finishClicking(alt);
    const last = toPx(now.points.at(-1));
    if (Math.hypot(last.x - here.x, last.y - here.y) < CLICK_PX) return;
    clicking = { ...now, points: [...now.points, p] };
  }

  function finishClicking(alt = false) {
    const now = clicking;
    clicking = null;
    hover = null;
    if (!now) return;
    if (now.points.length >= (now.form === 'polygon' ? 3 : 2)) search.addDrawn({ how: 'plan', form: now.form, stroke: now.points, tidy: !alt, tolerance: shiver(now.points) });
  }

  function onDoubleClick(event) {
    if (clicking) {
      event.preventDefault();
      const pts = clicking.points;
      if (pts.length >= 2) {
        const a = toPx(pts.at(-1));
        const b = toPx(pts.at(-2));
        if (Math.hypot(a.x - b.x, a.y - b.y) < CLICK_PX * 2) clicking = { ...clicking, points: pts.slice(0, -1) };
      }
      finishClicking(event.altKey);
      return;
    }
    const on = doubleClickOn(pressedOn(event.target) ?? recentPress(lastPress));
    lastPress = null;
    if (!on) return;
    const one = items.find((item) => item.clue.id === (on.remove ?? on.ask));
    // a corner of the shape picked taken away, while it keeps its fewest; a drawn point's handle is the point itself
    if (on.remove && one && !one.click && one.form !== 'point') {
      const left = withoutCorner(one.points, on.index, one.form);
      if (left) search.reshape(on.remove, left);
      return;
    }
    const here = local(event);
    search.setFocus(on.remove ?? on.ask);
    asking = { x: here.x, y: here.y + 30, change: on.remove ?? on.ask };
  }

  /** What the last press landed on, for the double click that may follow it. */
  let lastPress = null;

  /** A kind picked where the plan was clicked, or a tag with the kind it falls in: a point put there. */
  function picked(kind, named = {}) {
    const was = asking;
    asking = null;
    if (!was?.at) return;
    search.addDrawn({ how: 'plan', form: 'point', stroke: [was.at], kind, ...named });
    field?.focus?.({ preventScroll: true });
  }

  /** The script editor opened for the point clicked: Use as a thing puts a point there named by the query. */
  function scriptFor() {
    const was = asking;
    asking = null;
    if (!was?.at) return;
    search.openScript({ query: '', kind: null, onuse: ({ kind, query }) => search.addDrawn({ how: 'plan', form: 'point', stroke: [was.at], kind, query }) });
  }

  /** The picker on a clue asked about closed: the plan takes the keys again. */
  function askedDone() {
    asking = null;
    field?.focus?.({ preventScroll: true });
  }

  /** The arrows push and turn the drawn clue picked; Shift goes five times as far. */
  function nudge(key, shift) {
    const one = focused;
    if (!one || one.click || !one.points.length) return false;
    const step = shift ? 5 : 1;
    if (key === 'ArrowUp' || key === 'ArrowDown') {
      search.reshape(one.clue.id, pushShape({ points: one.points }, (key === 'ArrowUp' ? 1.05 : 1 / 1.05) ** step).points);
    } else if (key === 'ArrowLeft' || key === 'ArrowRight') {
      search.reshape(one.clue.id, turnShape({ points: one.points }, (key === 'ArrowLeft' ? -1 : 1) * step).points);
    } else return false;
    return true;
  }

  function onKey(event) {
    if (event.target?.closest?.('input, select, textarea')) return;
    if (clicking && event.key === 'Enter') {
      event.preventDefault();
      finishClicking(event.altKey);
    } else if (event.key === 'Escape' && (clicking || stroke.length)) {
      event.preventDefault();
      event.stopPropagation();
      clicking = null;
      hover = null;
      stroke = [];
    } else if ((event.key === 'Delete' || event.key === 'Backspace') && search.focus) {
      event.preventDefault();
      search.removeClue(search.focus);
    } else if (nudge(event.key, event.shiftKey)) event.preventDefault();
    else if (event.key === '0') fitAgain();
  }

  // a tool put away lets a stroke under way go
  const FORM_OF = { line: 'line', outline: 'polygon' };
  $effect(() => {
    const now = tool;
    if (clicking && FORM_OF[now] !== clicking.form) {
      clicking = null;
      hover = null;
    }
  });

  function askKind(event) {
    const bounds = event.currentTarget.closest('.lm-plan').getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    asking = { x: own.left - bounds.left - 14, y: own.top - bounds.top - 72, change: search.focus };
  }

  const cursor = $derived(movingGround ? 'move' : clicking || tool ? 'crosshair' : scale !== null ? 'grab' : 'default');
  const hint = $derived(
    clicking
      ? clicking.form === 'polygon'
        ? 'Click each corner, then the first again (Enter ends).'
        : 'Click along it, then double-click (Enter ends).'
      : ''
  );
</script>

<div class="lm-plan dark-surface" role="group" aria-label="The plan: the ground seen from above" bind:clientWidth={outerWidth} bind:clientHeight={outerHeight}>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    bind:this={field}
    class="lm-plan-field"
    style:cursor
    bind:clientWidth={width}
    bind:clientHeight={height}
    tabindex="0"
    role="application"
    aria-label="The ground seen from above, the eye in the middle"
    onwheel={onWheel}
    onpointerdown={onPointerDown}
    onpointermove={onPointerMove}
    onpointerup={onPointerUp}
    onpointerleave={() => !clicking && (hover = null)}
    ondblclick={onDoubleClick}
    onkeydown={onKey}
  >
    {#if width > 0 && height > 0}
      <svg {width} {height} aria-hidden="true" data-k={sc.k} data-knee={sc.knee}>
        <defs>
          <radialGradient id="lm-plan-glow" cx="50%" cy="50%" r="60%">
            <stop offset="0%" stop-color="rgba(255,255,255,0.05)" />
            <stop offset="100%" stop-color="rgba(255,255,255,0)" />
          </radialGradient>
        </defs>
        <rect class="lm-glow" {width} {height} fill="url(#lm-plan-glow)" />

        <!-- the scale ground: real imagery at true scale, a reference that moves no clue -->
        {#if tiles.length}
          <g class="lm-ground">
            {#each tiles as tile (tile.key)}
              <image href={tile.src} width="257" height="257" preserveAspectRatio="none" transform={tile.matrix} />
            {/each}
          </g>
        {/if}

        <!-- rings at round distances, the near ground stretched -->
        {#each rings as ring (ring.metres)}
          <circle class="lm-ring" class:strong={ring.strong} cx={eye.x} cy={eye.y} r={ring.px} />
        {/each}

        <!-- the gauges near the eye, at their true sizes -->
        {#each gaugesShown as gauge (gauge.id)}
          {@const label = toPx(gauge.at)}
          <g class="lm-gauge" data-gauge={gauge.id}>
            <polygon points={path(gauge.points.map(toPx))} />
            <text x={label.x} y={label.y} text-anchor="middle">{gauge.label}</text>
            <title>{gauge.title}</title>
          </g>
        {/each}

        <!-- what the photo sees: the lens at both ends of its range, over the rings -->
        <path class="lm-fov" d={sector(0, farthest, -fovHalf.max, fovHalf.max)} />
        <path class="lm-fov inner" d={sector(0, farthest, -fovHalf.min, fovHalf.min)} />
        {#each [-fovHalf.max, fovHalf.max] as edge (edge)}
          {@const end = at(edge, farthest)}
          <line class="lm-fov-edge" x1={eye.x} y1={eye.y} x2={end.x} y2={end.y} />
        {/each}
        {#each ringSays as label (label.metres)}
          <text class="lm-ring-say" x={label.x} y={label.y} text-anchor={label.anchor}>{label.text}</text>
        {/each}

        <!-- clicked clues: a ray, the band as a piece of ring, the dot -->
        {#each items.filter((one) => one.click) as one (one.clue.id)}
          {@const on = one.clue.id === search.focus}
          {@const band = BANDS.find((b) => b.id === one.clue.band) ?? BANDS[1]}
          {@const measured = Number.isFinite(one.clue.distance_m) && one.clue.distance_m > 0}
          {@const r0 = measured ? one.clue.distance_m / 1.25 : band.range[0]}
          {@const r1 = measured ? one.clue.distance_m * 1.25 : band.range[1]}
          {@const end = at(one.direction, farthest)}
          {@const dot = at(one.direction, one.metres)}
          {@const shown = { x: Math.min(width - 12, Math.max(12, dot.x)), y: Math.min(height - 12, Math.max(12, dot.y)) }}
          {@const clamped = shown.x !== dot.x || shown.y !== dot.y}
          <g class="lm-clue" class:on class:off={one.clue.off} class:none={one.clue.seen === false} style:--kind={one.kind?.colour}>
            <path class="lm-wedge" d={sector(Math.max(0, r0), Math.min(r1, farthest * 1.5), one.span[0], one.span[1])} />
            <line class="lm-ray" x1={eye.x} y1={eye.y} x2={end.x} y2={end.y} />
            <line class="lm-ray-hit" data-clue={one.clue.id} x1={eye.x} y1={eye.y} x2={end.x} y2={end.y} />
            {#if one.extra?.kind === 'polygon'}
              <polygon class="lm-extra" points={path(warp(one.extra.points, true))} />
            {:else if one.extra}
              <polyline class="lm-extra line" points={path(warp(one.extra.points))} />
            {/if}
            <g class="lm-dot" class:clamped data-clue={one.clue.id} data-dot="" transform="translate({fmt(shown.x)} {fmt(shown.y)})">
              {#if one.clue.sure}<circle class="lm-dot-sure" r={on ? 14.5 : 12.5} />{/if}
              <circle class="lm-dot-fill" r={on ? 10.5 : 8.5} />
              <text text-anchor="middle" dy="3.6">{one.n}</text>
            </g>
            {#if clamped && !sliding}
              <text class="lm-dot-say" x={shown.x + (shown.x > width / 2 ? -14 : 14)} y={shown.y + 4} text-anchor={shown.x > width / 2 ? 'end' : 'start'}>{roughDistance(one.metres, units)}</text>
            {/if}
          </g>
        {/each}

        <!-- the drawn clue picked: its halo, how loosely it is held -->
        {#if focused && !focused.click && focused.points.length}
          <g class="lm-halo" style:--kind={focused.kind?.colour}>
            {#each haloPieces(focused.points, focused.give) as piece, index (index)}
              <path d={sector(piece.r0, Math.min(piece.r1, farthest * 1.5), piece.a0, piece.a1)} />
            {/each}
          </g>
        {/if}

        <!-- drawn clues -->
        {#each items.filter((one) => !one.click) as one (one.clue.id)}
          {@const on = one.clue.id === search.focus}
          {@const pts = one.points.map(toPx)}
          {@const course = warp(one.points, one.form === 'polygon')}
          <g class="lm-shape" class:on class:off={one.clue.off} class:photo={one.clue.how === 'photo'} style:--kind={one.kind?.colour}>
            {#if one.clue.on_eye && pts.length}
              {@const nearest = pts.reduce((best, p) => (Math.hypot(p.x - eye.x, p.y - eye.y) < Math.hypot(best.x - eye.x, best.y - eye.y) ? p : best), pts[0])}
              <line class="lm-on-eye" x1={eye.x} y1={eye.y} x2={nearest.x} y2={nearest.y} />
            {/if}
            {#if one.form === 'line' && one.width / metresPerPixel(Math.min(...one.points.map(([x, y]) => Math.hypot(x, y))), sc) > 3}
              {@const band = roadBand(one.points, one.width)}
              {#if band}<polygon class="lm-shape-width" points={path(warp(band.points, true))} />{/if}
            {/if}
            {#if one.form === 'polygon'}
              <polygon class="lm-shape-body" data-clue={one.clue.id} points={path(course)} />
            {:else if one.form === 'line'}
              <polyline class="lm-shape-body line" data-clue={one.clue.id} points={path(course)} />
              <polyline class="lm-shape-hit" data-clue={one.clue.id} points={path(course)} />
            {/if}
            {#if pts.length}
              {@const label = one.form === 'point' ? pts[0] : one.form === 'polygon' ? toPx(centroidOf(one.points)) : pts[Math.floor((pts.length - 1) / 2)]}
              <g class="lm-badge" data-clue={one.clue.id} transform="translate({fmt(label.x)} {fmt(label.y)})">
                <circle r={one.form === 'point' ? (on ? 10.5 : 8.5) : on ? 9 : 7.5} />
                <text text-anchor="middle" dy="3.4">{one.n}</text>
              </g>
            {/if}
          </g>
        {/each}

        <!-- where the roads drawn meet -->
        {#each junctions as junction, index (index)}
          {@const at = toPx(junction.at)}
          <g class="lm-junction" transform="translate({fmt(at.x)} {fmt(at.y)})">
            <circle r="7.5" />
            <text text-anchor="middle" dy="3.4">{JUNCTION_MARK[junction.kind] ?? '+'}</text>
            <title>{JUNCTION_SAY[junction.kind] ?? 'A junction: the map must have one here'}</title>
          </g>
        {/each}

        <!-- the handles of the drawn clue picked -->
        {#if focused && !focused.click}
          {@const pts = focused.points.map(toPx)}
          <g class="lm-handles" style:--kind={focused.kind?.colour}>
            {#if handles}
              <g class="lm-give" data-handle="give-far" transform="translate({fmt(handles.far.x)} {fmt(handles.far.y)})">
                <circle r="9" class="lm-hit" />
                <rect x="-4" y="-4" width="8" height="8" transform="rotate(45)" />
                <title>Drag to hold how far it stands looser or tighter</title>
              </g>
              <g class="lm-give" data-handle="give-side" transform="translate({fmt(handles.side.x)} {fmt(handles.side.y)})">
                <circle r="9" class="lm-hit" />
                <rect x="-4" y="-4" width="8" height="8" transform="rotate(45)" />
                <title>Drag to hold its bearing looser or tighter</title>
              </g>
            {/if}
            {#if focused.form !== 'point'}
              <!-- corners crowded on screen (a zigzag, a winding track) shrink, so the shape they hold shows through -->
              {@const crowded = pts.some((p, index) => index > 0 && Math.hypot(p.x - pts[index - 1].x, p.y - pts[index - 1].y) < CORNER_ROOM)}
              {@const closed = focused.form === 'polygon'}
              {#each pts as p, index (index)}
                {@const q = pts[(index + 1) % pts.length]}
                {#if (closed || index < pts.length - 1) && Math.hypot(q.x - p.x, q.y - p.y) >= GHOST_ROOM}
                  {@const g = toPx(sideMiddle(focused.points, index))}
                  <circle class="lm-ghost" data-handle="ghost" data-clue={focused.clue.id} data-index={index} cx={g.x} cy={g.y} r="4"><title>{GHOST_TITLE}</title></circle>
                {/if}
              {/each}
              {#each pts as p, index (index)}
                <circle class="lm-corner" class:small={crowded} data-handle="corner" data-clue={focused.clue.id} data-index={index} cx={p.x} cy={p.y} r={crowded ? 2.5 : 4.5}><title>{CORNER_TITLE}</title></circle>
              {/each}
            {:else if pts.length}
              <circle class="lm-corner point" data-handle="corner" data-clue={focused.clue.id} data-index="0" cx={pts[0].x} cy={pts[0].y} r="12.5"><title>Drag it where it stands</title></circle>
            {/if}
            {#if handles}
              <g class="lm-knob" data-handle="push" transform="translate({fmt(handles.push.x)} {fmt(handles.push.y)}) rotate({fmt(handles.bc)})">
                <circle r="10.5" />
                <path d="M0,-6.5 L-3.2,-2.6 M0,-6.5 L3.2,-2.6 M0,-6.5 V6.5 M0,6.5 L-3.2,2.6 M0,6.5 L3.2,2.6" />
                <title>Drag farther or nearer: its bearings stay (↑ ↓)</title>
              </g>
              <g class="lm-knob" data-handle="turn" transform="translate({fmt(handles.turn.x)} {fmt(handles.turn.y)}) rotate({fmt(handles.bc)})">
                <circle r="10.5" />
                <path d="M-5,2.5 A6,6 0 0 1 5,2.5 M5,2.5 L5.6,-1.6 M5,2.5 L1.2,1.4" />
                <title>Drag to turn it about the eye (← →)</title>
              </g>
            {/if}
          </g>
        {/if}

        <!-- a stroke under way -->
        {#if stroke.length > 1}
          <polyline class="lm-stroke" points={path(warp(stroke))} />
        {/if}
        {#if clicking}
          {@const pts = clicking.points.map(toPx)}
          <polyline class="lm-stroke" points={path(warp(hover ? [...clicking.points, hover] : clicking.points))} />
          {#each pts as p, index (index)}
            <circle class="lm-stroke-corner" class:first={index === 0 && clicking.form === 'polygon'} cx={p.x} cy={p.y} r={index === 0 && clicking.form === 'polygon' ? 5.5 : 3.5} />
          {/each}
        {/if}

        <g class="lm-eye" transform="translate({fmt(eye.x)} {fmt(eye.y)})">
          <path d="M0,-12 L5,-3.5 L-5,-3.5 Z" />
          <circle r="4.5" />
        </g>
        {#if saying}
          <text class="lm-saying" x={saying.x + 14} y={saying.y - 12}>{saying.text}</text>
        {/if}
      </svg>
    {/if}

    <div class="lm-plan-top">
      {#if hint}<p class="lm-plan-hint" role="status">{hint}</p>{/if}
      {#if groundOn}
        <div class="lm-ground-bar" role="group" aria-label="The scale ground">
          <button type="button" class="lm-ground-move" class:on={movingGround} aria-pressed={movingGround} onclick={() => (movingGround = !movingGround)} title="Drag to move the ground, the wheel turns it: no clue moves">
            <Icon name="hand" size={12} />Move
          </button>
          <button type="button" onclick={() => turnGround(-15)} title="Turn the ground 15° left" aria-label="Turn the ground left"><Icon name="rotateLeft" size={12} /></button>
          <button type="button" onclick={() => turnGround(15)} title="Turn the ground 15° right" aria-label="Turn the ground right"><Icon name="rotateRight" size={12} /></button>
          <span class="lm-ground-sep"></span>
          {#each GAUGES as gauge (gauge.id)}
            <button type="button" class="lm-ground-gauge" class:on={gauges.includes(gauge.id)} aria-pressed={gauges.includes(gauge.id)} onclick={() => toggleGauge(gauge.id)} title={gauge.title}>{gauge.label}</button>
          {/each}
          <span class="lm-ground-credit">True scale · a reference only · Esri</span>
        </div>
      {/if}
      <span class="lm-gap"></span>
      <div class="lm-plan-corner" role="group" aria-label="The plan's frame">
        <button type="button" onclick={() => zoomBy(1 / 1.5)} title="Show farther" aria-label="Zoom out"><Icon name="minus" size={13} /></button>
        <button type="button" onclick={() => zoomBy(1.5)} title="Show closer" aria-label="Zoom in"><Icon name="plus" size={13} /></button>
        <button type="button" class:on={scale === null} aria-pressed={scale === null} onclick={fitAgain} title="Frame what is drawn (0)" aria-label="Frame what is drawn"><Icon name="centre" size={13} /></button>
        <button
          type="button"
          class:on={groundOn}
          aria-pressed={groundOn}
          disabled={!groundAt && !groundOn}
          onclick={toggleGround}
          title={groundAt ? 'Lay real ground under the plan at true scale, to size what is drawn' : 'Draw an area first: the ground is read from its middle'}
          aria-label="Scale ground"><Icon name="ruler" size={13} /></button
        >
        {#if onswap}
          <button type="button" onclick={onswap} title={swapped ? 'Put the photo back on top' : 'Put the plan on top'} aria-label={swapped ? 'Put the photo back on top' : 'Put the plan on top'}><Icon name="swap" size={13} /></button>
        {/if}
      </div>
    </div>
    {#if !groundOn && !search.clues.length}
      <p class="lm-plan-empty">Seen from above: draw here too, behind you included.</p>
    {/if}
  </div>

  <CameraRow {search} />
  <DrawClueBar {search} {units} onaskkind={askKind} />

  {#if asking?.change}
    <ItemPicker {search} id={asking?.change} x={asking.x} y={asking.y} width={outerWidth} height={outerHeight} onclose={askedDone} />
  {:else if asking}
    <KindPicker
      bounded={false}
      x={asking.x}
      y={asking.y}
      width={outerWidth}
      height={outerHeight}
      heading="What stands here?"
      tags
      form="point"
      prepared={search.loadedId}
      onpick={(kind) => picked(kind)}
      onpicktag={(entry) => picked(kindForTag(entry, null, 'point'), namedOf(entry))}
      onclose={() => (asking = null)}
      {search}
      fromQuery={search.queryThings}
      onscript={scriptFor}
    />
  {/if}
</div>

<style>
  .lm-plan {
    position: relative;
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-height: 0;
    background: #0d1014;
    color: var(--text-1);
  }
  .lm-plan-field {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: hidden;
    outline: none;
    touch-action: none;
    user-select: none;
  }
  .lm-plan-field:focus-visible {
    box-shadow: inset 0 0 0 1px var(--border-strong);
  }
  .lm-plan-field svg {
    position: absolute;
    inset: 0;
  }
  .lm-plan-top {
    position: absolute;
    top: 8px;
    left: 8px;
    right: 8px;
    z-index: 3;
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    gap: 6px;
    pointer-events: none;
  }
  .lm-plan-top > * {
    pointer-events: auto;
  }
  .lm-gap {
    flex: 1;
  }
  .lm-plan-hint {
    margin: 0;
    padding: 6px 10px;
    border-radius: var(--r-md);
    background: rgba(11, 13, 16, 0.8);
    color: #d4d4d4;
    font-size: var(--fs-xs);
  }
  .lm-plan-corner {
    display: inline-flex;
    gap: 2px;
    padding: 3px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 90%, transparent);
    box-shadow: 0 0 0 1px var(--border);
  }
  .lm-plan-corner button {
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-plan-corner button:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-plan-corner button.on {
    color: var(--accent);
  }
  .lm-plan-corner button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  /* the ground: faint, under everything drawn */
  .lm-ground {
    opacity: 0.42;
    pointer-events: none;
  }
  .lm-gauge polygon {
    fill: rgba(255, 255, 255, 0.04);
    stroke: rgba(255, 255, 255, 0.55);
    stroke-width: 1;
    stroke-dasharray: 3 3;
  }
  .lm-gauge text {
    fill: rgba(255, 255, 255, 0.6);
    font-size: 10px;
  }
  .lm-gauge {
    pointer-events: none;
  }
  /* at the top, beside the frame's buttons: the eye and the gauges stay clear below */
  .lm-ground-bar {
    flex: 0 1 auto;
    max-width: calc(100% - 190px);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px;
    padding: 4px 6px;
    border-radius: var(--r-md);
    background: rgba(11, 13, 16, 0.82);
    color: #d4d4d4;
    font-size: var(--fs-xs);
  }
  .lm-ground-bar button {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 24px;
    padding: 0 7px;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: var(--r-sm);
    background: transparent;
    color: #d4d4d4;
    font: inherit;
    cursor: pointer;
  }
  .lm-ground-bar button:hover {
    border-color: rgba(255, 255, 255, 0.32);
    color: #fff;
  }
  .lm-ground-bar button.on {
    border-color: color-mix(in srgb, var(--accent) 60%, transparent);
    color: #fff;
  }
  .lm-ground-gauge:not(.on) {
    color: rgba(255, 255, 255, 0.5);
  }
  .lm-ground-sep {
    width: 1px;
    height: 16px;
    margin: 0 2px;
    background: rgba(255, 255, 255, 0.14);
  }
  .lm-ground-credit {
    margin-left: auto;
    color: rgba(255, 255, 255, 0.45);
    font-size: 10px;
  }
  .lm-fov {
    fill: rgba(255, 255, 255, 0.025);
    pointer-events: none;
  }
  .lm-fov.inner {
    fill: rgba(255, 255, 255, 0.03);
  }
  .lm-fov-edge {
    stroke: rgba(255, 255, 255, 0.16);
    stroke-width: 1;
    pointer-events: none;
  }
  .lm-ring {
    fill: none;
    stroke: rgba(255, 255, 255, 0.08);
    stroke-width: 1;
    stroke-dasharray: 2 4;
    pointer-events: none;
  }
  .lm-ring.strong {
    stroke: rgba(255, 255, 255, 0.13);
  }
  .lm-ring-say {
    fill: rgba(255, 255, 255, 0.42);
    font-family: var(--font-mono);
    font-size: 10px;
    pointer-events: none;
  }
  .lm-wedge {
    fill: var(--kind);
    opacity: 0.09;
    pointer-events: none;
    transition: opacity var(--motion-hover) var(--ease);
  }
  .lm-clue.on .lm-wedge {
    opacity: 0.2;
  }
  .lm-ray {
    stroke: var(--kind);
    stroke-width: 1.25;
    opacity: 0.45;
    pointer-events: none;
  }
  .lm-clue.on .lm-ray {
    stroke-width: 2;
    opacity: 0.9;
  }
  .lm-clue.none .lm-ray {
    stroke-dasharray: 4 4;
  }
  .lm-ray-hit {
    stroke: transparent;
    stroke-width: 12;
    cursor: pointer;
  }
  .lm-extra.line {
    fill: none;
  }
  .lm-extra {
    fill: color-mix(in srgb, var(--kind) 14%, transparent);
    stroke: var(--kind);
    stroke-width: 1.5;
    opacity: 0.7;
    pointer-events: none;
  }
  .lm-dot {
    cursor: grab;
  }
  .lm-dot-fill {
    fill: var(--kind);
    stroke: #0d1014;
    stroke-width: 2;
  }
  .lm-clue.on .lm-dot-fill {
    stroke: #fff;
  }
  .lm-dot.clamped .lm-dot-fill {
    stroke-dasharray: 3 2;
  }
  .lm-clue.none .lm-dot-fill {
    fill: #0d1014;
    stroke: var(--kind);
    stroke-dasharray: 3 2;
  }
  .lm-dot text,
  .lm-badge text {
    fill: #111;
    font-size: 10.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .lm-clue.none .lm-dot text {
    fill: var(--kind);
  }
  .lm-dot-sure {
    fill: none;
    stroke: var(--kind);
    stroke-width: 1.5;
  }
  .lm-dot-say,
  .lm-saying {
    fill: var(--text-1);
    font-family: var(--font-mono);
    font-size: 10.5px;
    paint-order: stroke;
    stroke: #0d1014;
    stroke-width: 3px;
    pointer-events: none;
  }
  .lm-saying {
    font-size: 11px;
  }
  /* the halo: one soft wash, its pieces merged by the group's opacity */
  .lm-halo {
    opacity: 0.16;
    pointer-events: none;
    animation: lm-fade var(--motion-pop) var(--ease-out);
  }
  .lm-halo path {
    fill: var(--kind);
  }
  @keyframes lm-fade {
    from {
      opacity: 0;
    }
  }
  .lm-shape-body {
    fill: color-mix(in srgb, var(--kind) 20%, transparent);
    stroke: var(--kind);
    stroke-width: 2;
    stroke-linejoin: round;
    cursor: move;
  }
  .lm-shape-body.line {
    fill: none;
    stroke-width: 3;
    stroke-linecap: round;
  }
  /* a road's own width, to scale */
  .lm-shape-width {
    fill: var(--kind);
    fill-rule: nonzero;
    stroke: none;
    opacity: 0.2;
    pointer-events: none;
  }
  /* switched off: still there to pick and to switch on, faint */
  .lm-clue.off,
  .lm-shape.off {
    opacity: 0.38;
  }
  .lm-shape:not(.on) .lm-shape-body {
    opacity: 0.72;
  }
  .lm-shape-hit {
    fill: none;
    stroke: transparent;
    stroke-width: 14;
    cursor: move;
  }
  .lm-on-eye {
    stroke: var(--kind);
    stroke-width: 2;
    stroke-dasharray: 2 4;
    stroke-linecap: round;
    pointer-events: none;
  }
  .lm-badge {
    cursor: move;
  }
  .lm-badge circle {
    fill: var(--kind);
    stroke: #0d1014;
    stroke-width: 2;
  }
  .lm-shape.on .lm-badge circle {
    stroke: #fff;
  }
  /* where the roads drawn meet */
  .lm-junction circle {
    fill: #0d1014;
    stroke: #f4f1ea;
    stroke-width: 1.5;
  }
  .lm-junction text {
    fill: #f4f1ea;
    font-size: 9.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .lm-corner {
    fill: #fff;
    stroke: var(--kind);
    stroke-width: 2;
    cursor: grab;
  }
  .lm-corner.small {
    stroke-width: 1;
  }
  /* between two corners: dragged, it becomes one */
  .lm-ghost {
    fill: color-mix(in srgb, var(--kind) 35%, #0b0d10);
    stroke: #fff;
    stroke-width: 1.25;
    opacity: 0.75;
    cursor: copy;
  }
  .lm-ghost:hover {
    opacity: 1;
  }
  .lm-corner.point {
    fill: transparent;
    stroke: transparent;
    cursor: move;
  }
  .lm-knob {
    cursor: grab;
  }
  .lm-knob circle {
    fill: #f2f2f2;
    stroke: #0d1014;
    stroke-width: 1.5;
    transition: transform var(--motion-hover) var(--ease);
  }
  .lm-knob:hover circle {
    transform: scale(1.12);
  }
  .lm-knob path {
    fill: none;
    stroke: #16191d;
    stroke-width: 1.6;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .lm-give {
    cursor: grab;
  }
  .lm-give rect {
    fill: #0d1014;
    stroke: var(--kind);
    stroke-width: 1.5;
    opacity: 0.9;
  }
  .lm-give:hover rect {
    fill: var(--kind);
  }
  .lm-hit {
    fill: transparent;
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
  .lm-stroke-corner {
    fill: var(--accent);
    stroke: #0d1014;
    stroke-width: 1.5;
    pointer-events: none;
  }
  .lm-stroke-corner.first {
    fill: #0d1014;
    stroke: var(--accent);
    stroke-width: 2;
  }
  .lm-eye {
    pointer-events: none;
  }
  .lm-eye path {
    fill: rgba(255, 255, 255, 0.9);
  }
  .lm-eye circle {
    fill: #fff;
    stroke: #0d1014;
    stroke-width: 2;
  }
  .lm-plan-empty {
    position: absolute;
    left: 50%;
    bottom: 16px;
    margin: 0;
    padding: 5px 12px;
    border-radius: 999px;
    transform: translateX(-50%);
    background: rgba(11, 13, 16, 0.7);
    color: var(--text-2);
    font-size: var(--fs-xs);
    white-space: nowrap;
    pointer-events: none;
  }
</style>
