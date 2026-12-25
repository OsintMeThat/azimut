<script>
  /**
   * One place, put in two spots: both on the ground, how far apart, and the press on one that
   * keeps it. The engine, the free imagery and the marks are the ones Home's map draws with
   * (`tools/overview/PlaceMap.svelte`); the wheel and the drag look around.
   */
  import { onMount } from 'svelte';
  import { api } from '../../lib/api.js';
  import { createBasemaps } from '../../lib/map/basemap.js';
  import { createMapEngine } from '../../lib/map/engine.js';
  import { createSurface } from '../../lib/map/surface.js';
  import { formatDistance, midway } from '../../lib/measure.js';
  import { fmtCoords, prefs } from '../../lib/state.svelte.js';
  import { FREE_IMAGERY, layerCell } from '../../lib/usage.js';
  import JoinLine from './JoinLine.svelte';

  let { show, who, answer = '', onanswer } = $props();

  const SIDES = ['mine', 'theirs'];
  /** Closer than this on screen, two rings would cover one another. */
  const CROWDED = 40;
  const LINE = { stroke: '#ffffff', strokeWidth: 1.5, dash: '5 4', interactive: false };

  let mapEl = $state();
  let refused = $state(false);
  let layer = $state.raw(null);

  const said = (at) => fmtCoords(at.lat, at.lon);
  const apart = $derived(formatDistance(show.metres, prefs.units));

  /** `a` and `b` are where the two spots stand on screen: the distance goes beside their line. */
  function marks(a, b) {
    const crowded = Math.hypot(a.x - b.x, a.y - b.y) < CROWDED;
    const westIsMine = show.mine.lon <= show.theirs.lon;
    const long = Math.hypot(a.x - b.x, a.y - b.y) || 1;
    const over = b.x >= a.x ? 1 : -1; // the side of the line that looks up
    const [nx, ny] = [(over * (b.y - a.y)) / long, (over * (a.x - b.x)) / long];
    const off = crowded ? 26 : 13 + 22 * Math.abs(nx);
    return [
      { id: 'edge', kind: 'line', points: [show.mine, show.theirs], style: { ...LINE, stroke: '#000000', strokeWidth: 3.5, strokeOpacity: 0.45, dash: null } },
      { id: 'line', kind: 'line', points: [show.mine, show.theirs], style: LINE },
      { id: 'apart', kind: 'marker', at: midway(show.mine, show.theirs), className: 'join-apart', size: [0, 0], html: `<span style="transform: translate(calc(-50% + ${Math.round(nx * off)}px), calc(-50% + ${Math.round(ny * off)}px))">${apart}</span>`, keyboard: false },
      ...SIDES.map((side) => ({
        id: side, kind: 'marker', at: show[side], size: crowded ? [16, 16] : [28, 28],
        className: `join-spot ${(side === 'mine') === westIsMine ? 'west' : 'east'}${crowded ? ' crowded' : ''}`,
        html: '<i></i><b dir="auto"></b>', title: `Keep ${said(show[side])}`, zIndex: 2, onClick: () => onanswer?.(side),
      })),
    ];
  }

  onMount(() => {
    let teardown = null;
    let gone = false;
    build(() => gone).then((cleanup) => (gone ? cleanup?.() : (teardown = cleanup)));
    return () => {
      gone = true;
      teardown?.();
    };
  });

  async function build(isGone) {
    let engine;
    try {
      engine = await createMapEngine(mapEl, { view: { ...show.mine, zoom: 3 }, imperial: prefs.units === 'imperial', controls: false });
    } catch (error) {
      console.error(error);
      refused = true;
      return null;
    }
    const surface = createSurface(engine);
    engine.fitPoints([show.mine, show.theirs], { padding: 70, maxZoom: 18 });
    const [a, b] = SIDES.map((side) => engine.latLngToContainerPoint(show[side]));
    surface.set(marks(a, b));
    // the names are the analyst's own words, so they go in as text
    for (const side of SIDES) surface.element(side).querySelector('b').textContent = who[side];
    layer = surface;
    const basemaps = createBasemaps(engine);
    try {
      const provider = (await api.get('/api/satellite/providers')).find((one) => one.id === FREE_IMAGERY);
      if (provider && !isGone()) basemaps.show(provider, provider.id, layerCell(provider, engine.getZoom()));
    } catch {
      /* both spots and the distance still read on the empty ground */
    }
    return () => {
      basemaps.dispose();
      surface.destroy();
      engine.destroy();
      layer = null;
    };
  }

  $effect(() => {
    if (!layer) return;
    for (const side of SIDES) {
      const element = layer.element(side);
      element?.classList.toggle('on', answer === side);
      element?.classList.toggle('no', Boolean(answer) && answer !== side);
      element?.setAttribute('aria-pressed', String(answer === side));
      element?.setAttribute('aria-label', `${who[side]}: ${said(show[side])}`);
    }
  });
</script>

{#if refused}
  <p>{apart} apart. The map needs WebGL, which this browser does not have.</p>
  {#each SIDES as side (side)}
    <JoinLine {side} {who} {answer} title="Keep this spot" {onanswer}>{said(show[side])}</JoinLine>
  {/each}
{:else}
  <div class="ground dark-surface" bind:this={mapEl}></div>
{/if}

<style>
  p { margin: 0 0 8px; color: var(--text-2); font-size: var(--fs-sm); }
  .ground { position: relative; flex: 1; width: 100%; min-height: 220px; background: var(--bg-2); isolation: isolate; overflow: hidden; }

  /* the engine builds these, so their rules are reached through the ground */
  .ground :global(.join-spot) { cursor: pointer; }
  .ground :global(.join-spot i) {
    position: absolute; inset: 0; border: 3px solid #fff; border-radius: 50%; background: rgba(0, 0, 0, 0.45);
    box-shadow: 0 0 0 1px #000, inset 0 0 0 1px #000; transition: background var(--motion-hover) var(--ease);
  }
  .ground :global(.join-spot.crowded i) { border-width: 2px; }
  .ground :global(.join-spot b) {
    position: absolute; top: 50%; padding: 2px 8px; border-radius: 2px; background: rgba(15, 15, 15, 0.82); color: #fff;
    font-size: var(--fs-sm); font-weight: 600; white-space: nowrap; transform: translateY(-50%);
  }
  .ground :global(.join-spot.west b) { right: calc(100% + 5px); }
  .ground :global(.join-spot.east b) { left: calc(100% + 5px); }
  .ground :global(.join-spot:hover b) { background: #000; }
  .ground :global(.join-spot:focus-visible) { outline: none; }
  .ground :global(.join-spot:focus-visible b) { outline: 2px solid var(--accent); }
  .ground :global(.join-spot.on i) { background: var(--accent); }
  .ground :global(.join-spot.on b) { background: var(--accent); color: var(--accent-text); }
  .ground :global(.join-spot.no) { opacity: 0.55 !important; }
  .ground :global(.join-apart) { pointer-events: none; }
  .ground :global(.join-apart span) {
    position: absolute; top: 0; left: 0; color: #fff; font-size: var(--fs-sm); font-weight: 600; white-space: nowrap;
    text-shadow: 0 0 3px #000, 0 0 3px #000, 0 1px 2px #000;
  }
</style>
