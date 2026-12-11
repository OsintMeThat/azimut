<script>
  /**
   * From above, the plan's place: the traced layout laid flat, live, as the search will read it
   * (`lib/landmarks/above/`): straight down the frame as it is, oblique its far side opened out by the
   * tilt. No eye and no rings: the layout seen from straight above, its scale bar saying the metres the
   * search will try, a north arrow when the turn is known. A press on a traced thing picks it and a drag
   * moves it; picked, its corners drag one by one, a corner is added by dragging the ghost between two and
   * taken away by a double click on it, and a double click on the thing asks what it is (ItemPicker), as on
   * the photo. What is moved here is laid back on the frame through the camera (`unrectify`).
   *
   * Under it, what is said of the frame: how the camera looked (straight down, or oblique with its tilt
   * or the horizon drawn), whether everything in it is traced (then what the map draws there untraced
   * counts against a place), and where the scale comes from. What the analyst may know besides folds under
   * **If you know it**, every field optional: the lens, the drone's height or a scale typed, the way the
   * frame's top faced; it stays open while one holds a value, its foot saying what gives the scale. Then
   * the thing picked: its kind or what names it more closely, its width on the ground for a line, whether
   * the map may lack it, kept as drawn, delete. An outline traced as empty (Nothing here) is hatched, never a
   * thing, and says what it rules out: no building, no road, or neither.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import ItemPicker from './ItemPicker.svelte';
  import Seg from './Seg.svelte';
  import { kindOf, NONE_OF, noneOf } from '../../lib/landmarks/clues.js';
  import { elementJson, elementText, VIEWS } from '../../lib/landmarks/draw.js';
  import { EMPTY, fitPreview, UNSOUGHT, widthRho } from '../../lib/landmarks/above/pattern.js';
  import { groundQuad, rectify, unrectify } from '../../lib/landmarks/above/rectify.js';
  import { rangeText } from '../../lib/landmarks/sketch/edit.js';
  import { itemName, namedTitle } from '../../lib/landmarks/named.js';
  import { lackingText } from '../../lib/landmarks/features.js';
  import { junctionTitle } from '../../lib/landmarks/above/junctions.js';
  import { CORNER_TITLE, crowded, doubleClickOn, GHOST_TITLE, ghostsOf, pressedOn, recentPress, withCorner, withoutCorner } from '../../lib/landmarks/corners.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to swap the preview with the photo, and whether it stands in the photo's place. */
    onswap = null,
    swapped = false,
  } = $props();

  let width = $state(0);
  let height = $state(0);
  /** The hatching an empty outline is filled with, its own on the page. */
  const hatch = `aph${Math.random().toString(36).slice(2, 8)}`;
  let outerWidth = $state(0);
  let outerHeight = $state(0);
  let asking = $state(null);

  const read = $derived(search.aboveRead);
  const above = $derived(search.above);
  /** The fit held while a corner or a thing is dragged, so the layout does not reframe under the hand. */
  let heldFit = $state.raw(null);
  const fit = $derived(heldFit ?? (read.laid && width > 0 && height > 0 ? fitPreview(read.laid, { width, height }, 34) : null));
  const toPx = ([x, y]) => ({ x: fit.x0 + x * fit.scale, y: fit.y0 - y * fit.scale });
  const path = (pts) => pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  /** The frame's footprint on the ground, faint. */
  const quad = $derived(read.cam && fit ? groundQuad(read.cam).quad.map(toPx) : null);
  const index = $derived(new Map(search.items.map((one, i) => [one.id, i + 1])));
  const shown = $derived(
    (read.laid?.elements ?? []).map((laidOut) => {
      const element = search.items.find((one) => one.id === laidOut.id);
      const rho = element && read.cam ? widthRho(read.cam, elementJson(element)) : null;
      return { ...laidOut, n: index.get(laidOut.id), off: Boolean(element?.off), colour: kindOf(laidOut.kind)?.colour, band: rho && fit ? rho * fit.scale : 0, pieces: laidOut.pieces.map((piece) => piece.map(toPx)) };
    })
  );

  /** The scale bar: a round number of pixels, and the metres it spans at both ends of the scale searched. */
  const BAR_PX = 80;
  const bar = $derived(read.scale && fit ? rangeText((BAR_PX / fit.scale) * read.scale.low, (BAR_PX / fit.scale) * read.scale.high, units) : '');

  const picked = $derived(search.items.find((one) => one.id === search.focus) ?? null);
  const pickedName = $derived(picked ? itemName(picked, kindOf(picked.kind)?.label) : '');

  /** A pixel of the field back on the ground, in the layout's own units. */
  const fromPx = ({ x, y }) => [(x - fit.x0) / fit.scale, (fit.y0 - y) / fit.scale];
  /** A point of the field back on the frame, `[u, v]`, or null where no ray of the frame reaches. */
  const toFrame = (at) => (read.cam && fit ? unrectify(read.cam, fromPx(at)) : null);

  /** Where the traced lines meet, laid flat as the layout is (`above/junctions.js`). */
  const JUNCTION_MARK = { T: 'T', Y: 'Y', cross: '+' };
  const junctionDots = $derived.by(() => {
    if (!read.cam || !fit) return [];
    return search.junctions
      .map((one) => {
        const flat = rectify(read.cam, one.at);
        return flat && Number.isFinite(flat[0]) && Number.isFinite(flat[1]) ? { ...one, ...toPx(flat) } : null;
      })
      .filter(Boolean);
  });

  /** The picked thing's corners on the field, every one of them (null past the horizon's cut), and its ghosts. */
  const handles = $derived.by(() => {
    if (!picked || !read.cam || !fit) return { corners: [], ghosts: [] };
    const pts = picked.trace.photo.map((uv) => {
      const flat = rectify(read.cam, uv);
      return flat && Number.isFinite(flat[0]) && Number.isFinite(flat[1]) ? toPx(flat) : null;
    });
    const small = crowded(pts);
    return { corners: pts.map((p, index) => (p ? { ...p, index, small } : null)).filter(Boolean), ghosts: ghostsOf(pts, picked.form === 'polygon') };
  });

  /** Whether what the analyst may know shows: asked, or something is said there. */
  let knowing = $state(false);
  const known = $derived(Boolean(above.lens || above.height_m || above.scale || above.turn));
  const knowOpen = $derived(knowing || known);

  const number = (value) => (value === '' || value === null || value === undefined || !Number.isFinite(Number(value)) ? null : Number(value));
  const tilt = $derived(above.tilt_deg ?? 30);

  function setRange(key, which, value) {
    const now = key === 'scale' ? [above.scale?.metres_per_px_min ?? null, above.scale?.metres_per_px_max ?? null] : (above.height_m ?? [null, null]);
    const next = [...now];
    next[which] = number(value);
    if (next[0] === null && next[1] === null) return void search.setAbove({ [key]: null });
    const [a, b] = [next[0] ?? next[1], next[1] ?? next[0]];
    search.setAbove(key === 'scale' ? { scale: { metres_per_px_min: a, metres_per_px_max: b } } : { height_m: [a, b] });
  }

  function setTurn(key, value) {
    const said = number(value);
    if (key === 'deg' && said === null) return void search.setAbove({ turn: null });
    const now = above.turn ?? { deg: 0, give_deg: 10 };
    search.setAbove({ turn: { ...now, [key]: said ?? now[key] } });
  }

  function askKind(event) {
    const bounds = event.currentTarget.closest('.ap').getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    asking = { x: own.left - bounds.left - 14, y: own.top - bounds.top - 72, id: picked?.id };
  }

  // -- pressed, dragged and double-clicked on the field -------------------------------------------

  const CLICK_PX = 4;
  let field = $state();
  /** The press under way: a corner (`corner`, its index), a thing moved whole (`move`), or the blank field. */
  let press = null;
  /** What the last press landed on, for the double click that may follow it: the browser may aim it at the field. */
  let lastPress = null;

  function local(event) {
    const bounds = field.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  }
  const elementById = (id) => search.items.find((one) => one.id === id) ?? null;

  function onPointerDown(event) {
    if (event.button > 0 || event.target?.closest?.('button, input')) return;
    const at = local(event);
    asking = null;
    lastPress = pressedOn(event.target, { attr: 'data-element' });
    field.focus?.({ preventScroll: true });
    // a junction pressed: the two lines meet, or only pass
    const junction = event.target?.closest?.('[data-junction]');
    if (junction) {
      search.sayJunction(junction.getAttribute('data-junction'));
      return;
    }
    field.setPointerCapture?.(event.pointerId);
    const handle = event.target?.closest?.('[data-handle]');
    const hit = event.target?.closest?.('[data-element]');
    if (handle && picked && fit) {
      const id = picked.id;
      let index = Number(handle.getAttribute('data-index'));
      search.beginGesture();
      heldFit = fit;
      if (handle.getAttribute('data-handle') === 'ghost') {
        // a corner put where the ghost stood, then dragged: one edit
        const uv = toFrame(at);
        if (!uv) {
          search.endGesture();
          heldFit = null;
          return;
        }
        search.retrace(id, withCorner(picked.trace.photo, index, uv));
        index += 1;
      }
      press = { corner: id, index, from: at, moved: false };
      return;
    }
    if (hit) {
      const id = hit.getAttribute('data-element');
      search.setFocus(id);
      const element = elementById(id);
      const origin = toFrame(at);
      if (element && origin) {
        search.beginGesture();
        heldFit = fit;
        press = { move: id, from: at, origin, trace: element.trace.photo, moved: false };
      } else press = { pick: id, from: at, moved: false };
      return;
    }
    press = { blank: true, from: at, moved: false };
  }

  function onPointerMove(event) {
    if (!press) return;
    const at = local(event);
    if (!press.moved && Math.hypot(at.x - press.from.x, at.y - press.from.y) < CLICK_PX) return;
    press.moved = true;
    if (press.corner) {
      const uv = toFrame(at);
      const element = elementById(press.corner);
      if (uv && element) search.retrace(press.corner, element.trace.photo.map((point, i) => (i === press.index ? uv : point)));
    } else if (press.move) {
      const uv = toFrame(at);
      if (!uv) return;
      const [du, dv] = [uv[0] - press.origin[0], uv[1] - press.origin[1]];
      search.retrace(press.move, press.trace.map(([u, v]) => [u + du, v + dv]));
    }
  }

  function endPress() {
    const was = press;
    press = null;
    heldFit = null;
    if (was?.corner || was?.move) {
      // a line's end let go near another line of its kind is laid onto it, part of the drag's edit
      if (was.moved) search.joinEnds(was.corner ?? was.move);
      search.endGesture();
    }
    return was;
  }

  function onPointerUp() {
    const was = endPress();
    if (was?.blank && !was.moved) search.setFocus(null);
  }

  function onDoubleClick(event) {
    const on = doubleClickOn(pressedOn(event.target, { attr: 'data-element' }) ?? recentPress(lastPress));
    lastPress = null;
    if (!on) return;
    if (on.remove) {
      const element = elementById(on.remove);
      const left = element ? withoutCorner(element.trace.photo, on.index, element.form) : null;
      if (left) search.retrace(on.remove, left);
      return;
    }
    const at = local(event);
    const box = field.closest('.ap').getBoundingClientRect();
    const own = field.getBoundingClientRect();
    search.setFocus(on.ask);
    asking = { x: at.x + own.left - box.left, y: at.y + own.top - box.top, id: on.ask };
  }

  function onKey(event) {
    if (event.target?.closest?.('input, select, textarea')) return;
    if ((event.key === 'Delete' || event.key === 'Backspace') && picked) {
      event.preventDefault();
      search.removeClue(picked.id);
    }
  }

  /** What gives the scale the search tries, in the know box's foot: what was typed, or what was traced. */
  const scaleFrom = $derived.by(() => {
    const from = read.error ? [] : (read.scale?.from ?? []);
    if (from.includes('typed')) return 'the scale typed is the one searched';
    // what was typed, then what was traced: the sizes traced may narrow a height typed with no lens
    const typed = from.includes('height') ? (read.cam?.lensSaid ? 'the height and the lens typed' : 'the height typed') : '';
    const sized = [from.includes('houses') ? 'the houses' : '', from.includes('widths') ? 'the lines’ widths' : '', from.includes('vehicles') ? 'the vehicles' : ''].filter(Boolean);
    const traced = sized.length ? `${sized.length > 1 ? `${sized.slice(0, -1).join(', ')} and ${sized.at(-1)}` : sized[0]} traced` : '';
    const said = [typed, traced].filter(Boolean);
    if (!said.length) return '';
    // the height alone is one thing; anything else said is several
    return `${said.join(' and ')} ${said.length === 1 && typed === 'the height typed' ? 'gives' : 'give'} the scale`;
  });
</script>

<div class="ap dark-surface" role="group" aria-label="The layout seen from straight above" bind:clientWidth={outerWidth} bind:clientHeight={outerHeight}>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_static_element_interactions -->
  <div
    bind:this={field}
    class="ap-field"
    tabindex="0"
    bind:clientWidth={width}
    bind:clientHeight={height}
    onpointerdown={onPointerDown}
    onpointermove={onPointerMove}
    onpointerup={onPointerUp}
    onpointercancel={onPointerUp}
    ondblclick={onDoubleClick}
    onkeydown={onKey}
  >
    {#if fit && width > 0}
      <svg {width} {height} aria-hidden="true">
        <defs>
          <pattern id={hatch} width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line class="ap-hatch" x1="0" y1="0" x2="0" y2="7" /></pattern>
        </defs>
        {#if quad}<polygon class="ap-quad" points={path(quad)} />{/if}
        {#each shown as one (one.id)}
          {@const on = one.id === search.focus}
          <g class="ap-el" class:on class:off={one.off} class:empty={one.kind === EMPTY} style:--kind={one.colour}>
            {#each one.pieces as piece, i (i)}
              {#if one.shape === 'polygon'}
                <polygon class="ap-shape fill" data-element={one.id} points={path(piece)} style:fill={one.kind === EMPTY ? `url(#${hatch})` : null} />
              {:else}
                {#if one.band > 2}<polyline class="ap-band" points={path(piece)} stroke-width={one.band} />{/if}
                <polyline class="ap-shape" points={path(piece)} />
                <polyline class="ap-hit" data-element={one.id} points={path(piece)} />
              {/if}
            {/each}
            {#if one.pieces[0]?.length}
              {@const at = one.pieces[0][Math.floor((one.pieces[0].length - 1) / 2)]}
              <g class="ap-badge" data-element={one.id} transform="translate({at.x.toFixed(1)} {at.y.toFixed(1)})">
                <circle r={on ? 9 : 7.5} />
                <text text-anchor="middle" dy="3.4">{one.n}</text>
              </g>
            {/if}
          </g>
        {/each}
        {#each junctionDots as dot (dot.id)}
          <g class="ap-junction {dot.state}" class:pressable={dot.elements.length >= 2} data-junction={dot.elements.length >= 2 ? dot.id : null} transform="translate({dot.x.toFixed(1)} {dot.y.toFixed(1)})">
            <circle r={dot.state === 'maybe' ? 4.5 : 6.5} />
            {#if dot.state !== 'maybe'}<text text-anchor="middle" dy="3.2">{dot.state === 'pass' ? '×' : (JUNCTION_MARK[dot.kind] ?? '+')}</text>{/if}
            <title>{junctionTitle(dot)}</title>
          </g>
        {/each}
        {#if picked}
          <g class="ap-handles" style:--kind={kindOf(picked.kind)?.colour}>
            {#each handles.ghosts as ghost (ghost.after)}
              <circle class="ap-ghost" data-handle="ghost" data-element={picked.id} data-index={ghost.after} cx={ghost.x} cy={ghost.y} r="4"><title>{GHOST_TITLE}</title></circle>
            {/each}
            {#each handles.corners as corner (corner.index)}
              <circle class="ap-corner" class:small={corner.small} data-handle="corner" data-element={picked.id} data-index={corner.index} cx={corner.x} cy={corner.y} r={corner.small ? 2.5 : 4.5}><title>{CORNER_TITLE}</title></circle>
            {/each}
          </g>
        {/if}
      </svg>
    {/if}

    {#if above.turn}
      <div class="ap-north" title="North, from the way the frame's top faced" aria-label="North">
        <svg width="26" height="26" viewBox="-13 -13 26 26" aria-hidden="true">
          <g transform="rotate({-above.turn.deg})">
            <path d="M0,-10 L4,3 L0,0.5 L-4,3 Z" />
          </g>
        </svg>
        <span>N</span>
      </div>
    {/if}
    {#if onswap}
      <button type="button" class="ap-swap" onclick={onswap} title={swapped ? 'Put the photo back on top' : 'Put the layout on top'} aria-label={swapped ? 'Put the photo back on top' : 'Put the layout on top'}
        ><Icon name="swap" size={13} /></button
      >
    {/if}

    {#if !search.items.length}
      <p class="ap-empty">Seen from above, the frame is a map: trace its roads and houses.</p>
    {:else if read.error}
      <p class="ap-say bad" role="status">{read.error}</p>
    {:else if bar}
      <div class="ap-scale" title="What the search tries, from the smallest scale to the largest">
        <span class="ap-scale-bar" style:width="{BAR_PX}px"></span>
        <span>{bar}</span>
      </div>
    {/if}
  </div>

  <div class="ap-bar">
    {#if search.aboveSaid}<p class="ap-said">{search.aboveSaid}</p>{/if}
    <div class="ap-row">
      <Seg
        label="How the camera looked"
        size="sm"
        options={VIEWS}
        on={(id) => above.view === id}
        onpick={(id) => search.setAbove(id === 'oblique' && above.tilt_deg === null && !above.horizon ? { view: 'oblique', tilt_deg: tilt } : { view: id })}
      />
      {#if above.view === 'oblique'}
        {#if above.horizon}
          <span class="ap-quiet" title="The tilt is read from the horizon drawn on the frame">Tilt from the horizon</span>
          <button type="button" class="ap-x" title="Let the horizon go: the tilt it gave stays" aria-label="Let the horizon go" onclick={() => search.setHorizon(null)}><Icon name="x" size={11} /></button>
        {:else}
          <label class="ap-tilt" title="How far from straight down the camera looked">
            <span>Tilt</span>
            <input
              type="range"
              min="0"
              max="80"
              step="1"
              value={tilt}
              onpointerdown={() => search.beginGesture()}
              onpointerup={() => search.endGesture()}
              oninput={(event) => search.setAbove({ tilt_deg: Number(event.currentTarget.value) })}
              onchange={() => search.endGesture()}
              aria-label="Tilt from straight down in degrees"
            />
            <span class="mono">{Math.round(tilt)}°</span>
          </label>
        {/if}
      {/if}
      <label class="ap-check" title="Roads and houses the map draws in the frame that you did not trace count against a place">
        <input type="checkbox" checked={above.complete} onchange={(event) => search.setAbove({ complete: event.currentTarget.checked })} />
        <span>Everything in the frame is traced</span>
      </label>
      <span class="ap-gap"></span>
      <button type="button" class="ap-know" class:on={knowOpen} aria-expanded={knowOpen} disabled={known} onclick={() => (knowing = !knowing)} title={known ? 'Open while something is said there' : 'The lens, the height, the scale or the way it faced, if you know them'}>
        If you know it<Icon name={knowOpen ? 'chevronUp' : 'chevronDown'} size={11} />
      </button>
    </div>
    {#if read.scale?.says?.length && !read.error}<p class="ap-note">{read.scale.says.join(' ')}</p>{/if}
    {#if knowOpen}
      <div class="ap-know-box" role="group" aria-label="If you know it">
        <label class="ap-in" title="The lens's width, degrees across the frame: none said, a drone's usual 70°">
          <span class="ap-in-name">Lens</span>
          <input class="input mono" type="number" min="5" max="150" step="1" placeholder="70" value={above.lens?.hfov_deg ?? ''} onchange={(event) => search.setAbove({ lens: number(event.currentTarget.value) ? { hfov_deg: number(event.currentTarget.value) } : null })} aria-label="Lens width in degrees" />°
        </label>
        <span class="ap-in" title="The drone's height over the ground, a range">
          <span class="ap-in-name">Height</span>
          <input class="input mono" type="number" min="1" step="5" placeholder="min" value={above.height_m?.[0] ?? ''} onchange={(event) => setRange('height_m', 0, event.currentTarget.value)} aria-label="Lowest height in metres" />–<input
            class="input mono"
            type="number"
            min="1"
            step="5"
            placeholder="max"
            value={above.height_m?.[1] ?? ''}
            onchange={(event) => setRange('height_m', 1, event.currentTarget.value)}
            aria-label="Highest height in metres"
          />m
        </span>
        <span class="ap-in" title="Or the metres a pixel spans at the frame's middle, a range">
          <span class="ap-in-name">or scale</span>
          <input class="input mono" type="number" min="0.005" step="0.01" placeholder="min" value={above.scale?.metres_per_px_min ?? ''} onchange={(event) => setRange('scale', 0, event.currentTarget.value)} aria-label="Fewest metres per pixel" />–<input
            class="input mono"
            type="number"
            min="0.005"
            step="0.01"
            placeholder="max"
            value={above.scale?.metres_per_px_max ?? ''}
            onchange={(event) => setRange('scale', 1, event.currentTarget.value)}
            aria-label="Most metres per pixel"
          />m/px
        </span>
        <span class="ap-in" title="The compass way the frame's top faced, give or take">
          <span class="ap-in-name">Facing</span>
          <input class="input mono" type="number" min="0" max="359" step="1" placeholder="any" value={above.turn?.deg ?? ''} onchange={(event) => setTurn('deg', event.currentTarget.value)} aria-label="Facing in degrees" />°
          {#if above.turn}±<input class="input mono" type="number" min="0" max="180" step="1" value={above.turn.give_deg} onchange={(event) => setTurn('give_deg', event.currentTarget.value)} aria-label="Facing give in degrees" />°{/if}
        </span>
        <p class="ap-quiet ap-know-say">{scaleFrom ? `All optional: ${scaleFrom}.` : 'One of these, or a house traced, gives the scale.'}</p>
      </div>
    {/if}
  </div>

  {#if picked}
    {@const kind = kindOf(picked.kind)}
    <div class="ap-picked" class:off={picked.off} style:--kind={kind?.colour}>
      <button
        type="button"
        class="ap-who"
        onclick={askKind}
        title={namedTitle(picked) ? `${namedTitle(picked)}: change what it is` : 'Change what it is'}
        aria-label="Element {index.get(picked.id)}: {pickedName}, change what it is"
      >
        <span class="ap-n">{index.get(picked.id)}</span>
        <KindGlyph kind={picked.kind} size={14} />
        <span class="ap-who-name">{pickedName}</span>
        <Icon name="chevronDown" size={11} />
      </button>
      {#if picked.found}
        <button type="button" class="ap-found" title="Found by the app: press to keep it as yours" onclick={() => search.updateClue(picked.id, { found: false })}>Found · Keep</button>
      {/if}
      <span class="ap-where">{elementText(picked)}</span>
      {#if picked.form === 'line'}
        <label class="ap-in" title="What it measures across on the ground, if known">
          <input class="input mono" type="number" min="0.5" max="200" step="0.5" placeholder="?" value={picked.width_m ?? ''} onchange={(event) => search.updateClue(picked.id, { width_m: number(event.currentTarget.value) })} aria-label="Width on the ground in metres" />m wide
        </label>
      {/if}
      {#if picked.kind === EMPTY}
        <Seg label="What is not there" size="sm" options={NONE_OF} on={(id) => noneOf(picked.none).id === id} onpick={(id) => search.updateClue(picked.id, { none: id })} />
      {:else if !UNSOUGHT.includes(picked.kind)}
        <label class="ap-check" title="A miss on the map never counts against a place">
          <input type="checkbox" checked={picked.mapped === 'maybe'} onchange={(event) => search.updateClue(picked.id, { mapped: event.currentTarget.checked ? 'maybe' : 'auto' })} />
          <span>May be missing from the map</span>
        </label>
      {/if}
      {#if picked.raw}
        <label class="ap-check" title="Not straightened or squared">
          <input type="checkbox" checked={!picked.smart} onchange={(event) => search.setTidy(picked.id, !event.currentTarget.checked)} />
          <span>Keep it as drawn</span>
        </label>
      {/if}
      <span class="ap-gap"></span>
      <button type="button" class="ap-x" onclick={() => search.removeClue(picked.id)} title="Delete it (Delete)" aria-label="Delete element {index.get(picked.id)}"><Icon name="trash" size={13} /></button>
      {#if picked.off}
        <p class="ap-picked-note">Switched off: it stays drawn and is left out of the search.</p>
      {:else if search.waiting.includes(picked.id)}
        <p class="ap-picked-note">{kind?.label ?? 'Its kind'} {lackingText({ megabytes: search.estimate?.lacks?.megabytes })}.</p>
      {/if}
    </div>
  {/if}

  {#if asking?.id}
    <ItemPicker {search} id={asking?.id} x={asking.x} y={asking.y} width={outerWidth} height={outerHeight} onclose={() => (asking = null)} />
  {/if}
</div>

<style>
  .ap {
    position: relative;
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-height: 0;
    background: #0d1014;
    color: var(--text-1);
  }
  .ap-field {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: hidden;
  }
  .ap-field svg {
    position: absolute;
    inset: 0;
  }
  .ap-quad {
    fill: rgba(255, 255, 255, 0.025);
    stroke: rgba(255, 255, 255, 0.18);
    stroke-width: 1;
    stroke-dasharray: 4 4;
  }
  .ap-shape {
    fill: none;
    stroke: var(--kind);
    stroke-width: 2.5;
    stroke-linejoin: round;
    stroke-linecap: round;
    cursor: pointer;
  }
  .ap-shape.fill {
    fill: color-mix(in srgb, var(--kind) 20%, transparent);
    stroke-width: 1.75;
  }
  .ap-el:not(.on) .ap-shape {
    opacity: 0.75;
  }
  /* nothing here: a hatched patch, dashed, never read as a thing */
  .ap-el.empty .ap-shape {
    stroke-dasharray: 5 4;
  }
  .ap-hatch {
    stroke: rgba(201, 206, 214, 0.55);
    stroke-width: 1.5;
  }
  /* switched off: left out of the search, faint */
  .ap-el.off {
    opacity: 0.38;
  }
  .ap-el.on .ap-shape {
    stroke-width: 3.25;
  }
  .ap-band {
    fill: none;
    stroke: var(--kind);
    stroke-linecap: round;
    stroke-linejoin: round;
    opacity: 0.22;
    pointer-events: none;
  }
  .ap-hit {
    fill: none;
    stroke: transparent;
    stroke-width: 14;
    cursor: pointer;
  }
  .ap-badge {
    cursor: pointer;
  }
  .ap-badge circle {
    fill: var(--kind);
    stroke: #0d1014;
    stroke-width: 2;
  }
  .ap-el.on .ap-badge circle {
    stroke: #fff;
  }
  .ap-badge text {
    fill: #111;
    font-size: 10.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .ap-north {
    position: absolute;
    top: 10px;
    left: 10px;
    display: grid;
    justify-items: center;
    color: rgba(255, 255, 255, 0.7);
    font-size: 9.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .ap-north path {
    fill: rgba(255, 255, 255, 0.85);
  }
  .ap-swap {
    position: absolute;
    top: 8px;
    right: 8px;
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border: none;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 90%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-2);
    cursor: pointer;
  }
  .ap-swap:hover {
    color: var(--text-1);
  }
  .ap-empty,
  .ap-say {
    position: absolute;
    left: 50%;
    bottom: 14px;
    max-width: calc(100% - 32px);
    margin: 0;
    padding: 5px 12px;
    border-radius: var(--r-md);
    transform: translateX(-50%);
    background: rgba(11, 13, 16, 0.75);
    color: var(--text-2);
    font-size: var(--fs-xs);
    text-align: center;
    pointer-events: none;
  }
  .ap-say.bad {
    color: var(--warn);
  }
  .ap-scale {
    position: absolute;
    left: 12px;
    bottom: 12px;
    display: grid;
    gap: 3px;
    color: var(--text-2);
    font-family: var(--font-mono);
    font-size: 10.5px;
    pointer-events: none;
  }
  .ap-scale-bar {
    height: 5px;
    border: 1.5px solid rgba(255, 255, 255, 0.7);
    border-top: none;
  }
  .ap-bar {
    display: flex;
    flex: none;
    flex-direction: column;
    gap: 8px;
    padding: 8px 12px 9px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .ap-said {
    margin: 0;
    color: var(--text-1);
  }
  .ap-note,
  .ap-quiet {
    margin: 0;
    color: var(--text-3);
  }
  .ap-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 12px;
  }
  .ap-gap {
    flex: 1;
  }
  .ap-know {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 26px;
    padding: 0 9px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
  }
  .ap-know:hover:not(:disabled) {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .ap-know.on {
    color: var(--text-1);
  }
  .ap-know:disabled {
    cursor: default;
  }
  .ap-know-box {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 16px;
    padding: 8px 10px;
    border-radius: var(--r-md);
    background: var(--bg-0);
    box-shadow: inset 0 0 0 1px var(--border);
    animation: ap-in var(--motion-pop) var(--ease-out);
  }
  @keyframes ap-in {
    from {
      opacity: 0;
    }
  }
  .ap-know-say {
    flex-basis: 100%;
  }
  .ap-tilt,
  .ap-in {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    color: var(--text-2);
  }
  .ap-in-name {
    margin-right: 3px;
    color: var(--text-3);
  }
  .ap-tilt input {
    width: 120px;
    accent-color: var(--accent);
  }
  .ap-in input {
    width: 58px;
    height: 24px;
    padding: 2px 5px;
    font-size: var(--fs-xs);
  }
  .ap-x {
    display: grid;
    flex: none;
    place-items: center;
    width: 26px;
    height: 26px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .ap-x:hover {
    color: var(--danger);
    background: var(--danger-soft);
  }
  /* the element picked, as the clue picked reads from the ground */
  .ap-picked {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 14px;
    padding: 9px 12px 10px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    box-shadow: inset 3px 0 0 var(--kind, transparent);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .ap-picked.off {
    box-shadow: inset 3px 0 0 var(--border-strong);
  }
  .ap-who {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 28px;
    padding: 0 9px 0 3px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--bg-2);
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .ap-who:hover {
    border-color: color-mix(in srgb, var(--kind) 60%, var(--border));
  }
  .ap-who :global(svg[data-icon]) {
    color: var(--text-2);
  }
  .ap-who-name {
    color: var(--text-1);
    font-weight: 600;
  }
  .ap-n {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    background: var(--kind);
    color: #111;
    font-size: 11px;
    font-weight: 700;
  }
  .ap-picked.off .ap-n {
    background: var(--bg-3);
    color: var(--text-2);
  }
  .ap-where {
    color: var(--text-2);
  }
  .ap-found {
    height: 22px;
    padding: 0 9px;
    border: 1px dashed var(--border-strong);
    border-radius: 999px;
    background: var(--bg-2);
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
  }
  .ap-found:hover {
    border-style: solid;
    color: var(--text-1);
  }
  .ap-picked-note {
    flex-basis: 100%;
    margin: 0;
    color: var(--text-3);
  }
  .ap-field:focus {
    outline: none;
  }
  /* where traced lines meet, as on the photo */
  .ap-junction circle {
    fill: #0d1014;
    stroke: #f4f1ea;
    stroke-width: 1.5;
  }
  .ap-junction text {
    fill: #f4f1ea;
    font-size: 9px;
    font-weight: 700;
    pointer-events: none;
  }
  .ap-junction.pressable {
    cursor: pointer;
  }
  .ap-junction.meet circle {
    stroke: var(--accent);
    stroke-width: 2.25;
  }
  .ap-junction.pass circle {
    stroke-dasharray: 2 2;
    opacity: 0.8;
  }
  .ap-junction.maybe circle {
    fill: transparent;
    stroke-dasharray: 2 2;
  }
  /* the picked thing's corners and the ghosts between them, as on the photo */
  .ap-corner {
    fill: #fff;
    stroke: var(--kind);
    stroke-width: 2;
    cursor: grab;
  }
  .ap-corner.small {
    stroke-width: 1;
  }
  .ap-ghost {
    fill: color-mix(in srgb, var(--kind) 35%, #0d1014);
    stroke: #fff;
    stroke-width: 1.25;
    opacity: 0.75;
    cursor: copy;
  }
  .ap-ghost:hover {
    opacity: 1;
  }
  .ap-check {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    color: var(--text-1);
    cursor: pointer;
  }
</style>
