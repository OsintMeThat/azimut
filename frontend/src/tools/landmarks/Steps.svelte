<script>
  /**
   * The side of Landmarks: four numbered steps, each lit once done. Photo lists the clues, what each
   * tells once scored (the coach), and which way the photo may face; Area says what was drawn on the
   * map; Map data says how much the area needs before anything is fetched, loads it on the press and
   * follows it; Results holds the answer, scored again a moment after any clue changes.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import Coach from './Coach.svelte';
  import Results from './Results.svelte';
  import { areaText, DIRECTIONS, facingText, toggleFacing } from '../../lib/horizon/find.js';
  import { BANDS, cluesText, isDrawn, kindOf, roughDistance, whereText } from '../../lib/landmarks/clues.js';
  import { drawnText } from '../../lib/landmarks/draw.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to lay the plan at a place, `{ lat, lon, heading }`. */
    onlay = () => {},
    /** Asked to look closer at places, `(spots, ids?)`: Results offers it. */
    onlookcloser = null,
  } = $props();

  /** What the coach and the results number and name: every clue in the list's order, or the traced elements. */
  const sent = $derived(search.listed);

  const pictureDone = $derived(Boolean(search.picture) && search.items.length > 0);
  const aboveMode = $derived(search.mode === 'above');
  /** What is traced from above, in a line: "2 roads · 5 buildings". */
  const tracedText = $derived.by(() => {
    const counts = new Map();
    for (const one of search.items) counts.set(one.kind, (counts.get(one.kind) ?? 0) + 1);
    return [...counts].map(([kind, n]) => `${n} ${(kindOf(kind)?.label ?? kind).toLowerCase()}`).join(' · ');
  });
  const areaDone = $derived(search.areaOk);
  const resultDone = $derived(Boolean(search.result) && !search.stale);

  const estimate = $derived(search.estimate);
  const prepared = $derived(search.prepared);
  const unloaded = $derived(search.unloaded);
  const progress = $derived(prepared?.tiles > 0 ? Math.round((100 * (prepared.done ?? 0)) / prepared.tiles) : 0);

  const sizeText = (mb) => (!(mb > 0) ? 'nothing to fetch' : mb < 1 ? 'under 1 MB' : `${Math.round(mb)} MB`);
  const tilesText = (n) => `${n.toLocaleString('en-US')} tile${n === 1 ? '' : 's'}`;
  const missingText = (missing) => (Array.isArray(missing) ? missing.filter((one) => typeof one === 'string' && one) : []).join(', ');
  const bandText = (clue) =>
    isDrawn(clue) ? '' : Number.isFinite(clue.distance_m) ? roughDistance(clue.distance_m, units) : (BANDS.find((band) => band.id === clue.band)?.label ?? '');
  const where = (clue) => (isDrawn(clue) ? drawnText(clue, search.view, units) : whereText(clue, search.fov));
</script>

<div class="lm-steps">
  <ol>
    <li class="lm-step" class:done={pictureDone}>
      <h3><span class="lm-num">1</span>Photo</h3>
      {#if !search.picture}
        <p class="lm-say">Add the photo first.</p>
      {:else if aboveMode}
        <p class="lm-say">{search.items.length ? `Traced from above: ${tracedText}.` : 'Trace the frame’s roads and houses on it: from above, it is a map.'}</p>
        {#if search.aboveRead.error && search.items.length}<p class="lm-say warn">{search.aboveRead.error}</p>{/if}
      {:else if !search.clues.length}
        <p class="lm-say">Draw what it shows, on the photo or the plan: the road you stand on first.</p>
      {:else}
        <p class="lm-say">{cluesText(search.clues)}</p>
        {#if search.skipped.length}
          <p class="lm-say warn">{search.skipped.length === 1 ? 'One clue lays nothing on the ground: it is left out of the search and the save.' : `${search.skipped.length} clues lay nothing on the ground: they are left out of the search and the save.`}</p>
        {/if}
        <ul class="lm-clues">
          {#each search.clues as clue, index (clue.id)}
            {@const kind = kindOf(clue.kind)}
            {@const on = clue.id === search.focus}
            <li>
              <button type="button" class="lm-clue-row" class:on class:none={clue.seen === false} style:--kind={kind?.colour} onclick={() => search.setFocus(clue.id)} aria-pressed={on}>
                <span class="lm-clue-n">{index + 1}</span>
                <KindGlyph kind={clue.kind} size={14} />
                <span class="lm-clue-name">{kind?.label}{clue.seen === false ? ', none' : ''}</span>
                <span class="lm-clue-where">{where(clue)}</span>
                <span class="lm-clue-far">{bandText(clue)}</span>
              </button>
            </li>
          {/each}
        </ul>
        <Coach result={search.result} clues={sent} stale={search.stale} focus={search.focus} onfocus={(id) => search.setFocus(id)} />
      {/if}
      {#if search.picture && !aboveMode}
        <div class="lm-row">
          <span class="lm-name" title="Which way the photo may face">Facing</span>
          <div class="lm-compass" role="group" aria-label="Which way the photo may face">
            {#each DIRECTIONS as direction (direction.id)}
              {@const on = search.facing.includes(direction.id)}
              <button type="button" class:on aria-pressed={on} onclick={() => search.setFacing(toggleFacing(search.facing, direction.id))}>{direction.label}</button>
            {/each}
          </div>
        </div>
        <p class="lm-say quiet">{search.facing.length ? `Facing ${facingText(search.facing)}.` : 'Any way, until a direction is ticked.'}</p>
      {/if}
    </li>

    <li class="lm-step" class:done={areaDone}>
      <h3><span class="lm-num">2</span>Area</h3>
      {#if search.area.length >= 3}
        <p class="lm-say">{areaText(search.area)}</p>
        {#if search.areaProblem}<p class="lm-say bad">{search.areaProblem}</p>{/if}
      {:else}
        <p class="lm-say">Click each corner of the area on the map, where the photo may have been taken.</p>
      {/if}
    </li>

    <li class="lm-step" class:done={search.ready && !unloaded.length}>
      <h3><span class="lm-num">3</span>Map data</h3>
      {#if !areaDone}
        <p class="lm-say">Draw the area first.</p>
      {:else if search.loading}
        <p class="lm-say" role="status">Loading · {(prepared.done ?? 0).toLocaleString('en-US')} of {tilesText(prepared.tiles ?? 0)}</p>
        <div class="lm-bar" aria-hidden="true"><span style:width="{progress}%"></span></div>
        <div class="lm-acts">
          <button type="button" class="btn btn-sm" onclick={() => search.stopLoading()}><Icon name="x" size={13} />Stop</button>
        </div>
      {:else if search.ready && !unloaded.length}
        <p class="lm-say">Loaded · {tilesText(prepared.tiles ?? 0)}</p>
        {#if missingText(prepared.missing)}
          <p class="lm-say warn">Not reached: {missingText(prepared.missing)}.</p>
        {/if}
        <div class="lm-pills">
          <button
            type="button"
            class:on={search.coverageOn}
            aria-pressed={search.coverageOn}
            title="Tints the tiles where the map holds little"
            onclick={() => search.setCoverage(!search.coverageOn)}>Thin map here</button
          >
        </div>
      {:else}
        {#if unloaded.length}
          <p class="lm-say">{unloaded.map((kind) => kindOf(kind)?.label).join(', ')} not loaded here yet.</p>
        {/if}
        {#if estimate?.error}
          <p class="lm-say bad">{estimate.error}</p>
        {:else if estimate?.too_big}
          <p class="lm-say bad">{estimate.reason || 'This area needs too much map data: draw a smaller one.'}</p>
        {:else if estimate}
          <p class="lm-say">{tilesText(estimate.tiles ?? 0)}{estimate.cached ? `, ${estimate.cached.toLocaleString('en-US')} already here` : ''}.</p>
        {:else}
          <p class="lm-say quiet" role="status">Weighing the data…</p>
        {/if}
        {#if search.loadError}<p class="lm-say bad">{search.loadError}</p>{/if}
        {#if search.stopped}
          <p class="lm-say quiet">Stopped. What came in is kept.</p>
        {/if}
        <div class="lm-acts">
          <button
            type="button"
            class="btn btn-sm btn-primary"
            disabled={!estimate || Boolean(estimate.error) || Boolean(estimate.too_big)}
            onclick={() => search.prepare()}
          >
            <Icon name="download" size={13} />{search.failed ? 'Try again' : 'Load map data'}{estimate && !estimate.error && !estimate.too_big ? ` · ${sizeText(estimate.megabytes)}` : ''}
          </button>
        </div>
        <p class="lm-say quiet">Roads, water, buildings and land cover from OpenStreetMap, Overture and ESA WorldCover, kept for next time.</p>
      {/if}
    </li>

    <li class="lm-step" class:done={resultDone}>
      <h3>
        <span class="lm-num">4</span>Results
        {#if search.scoring}<span class="lm-busy" role="status">Scoring…</span>{/if}
      </h3>
      {#if !search.ready}
        <p class="lm-say">{search.result ? 'Scored on data no longer loaded: load it to score again.' : 'Load the map data to score the clues.'}</p>
      {:else if !search.items.length}
        <p class="lm-say">{aboveMode ? 'Trace something on the frame to search.' : 'Add a clue to score.'}</p>
      {:else if aboveMode && !search.aboveRead.scale}
        <p class="lm-say">{search.aboveRead.error || 'Say the drone’s height, or trace a house or a road’s width.'}</p>
      {:else if !search.result && !search.error}
        <p class="lm-say quiet">{aboveMode ? 'Searching the area…' : 'Scoring the clues…'}</p>
      {/if}
      {#if search.error}<p class="lm-say bad">{search.error}</p>{/if}
      {#if search.result}
        <div class="lm-result" class:stale={search.stale}>
          <Results result={search.result} clues={sent} selected={search.selected} onselect={(value) => search.select(value)} {onlay} {onlookcloser} />
        </div>
      {/if}
    </li>
  </ol>
</div>

<style>
  .lm-steps {
    padding: 14px;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  ol {
    display: grid;
    gap: 18px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lm-step {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 7px;
  }
  .lm-step h3 {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0;
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .lm-num {
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--bg-2);
    color: var(--text-2);
    font-size: 11px;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-step.done .lm-num {
    background: var(--accent);
    color: var(--accent-text);
  }
  .lm-busy {
    margin-left: auto;
    color: var(--text-3);
    font-size: var(--fs-xs);
    font-weight: 400;
  }
  .lm-say {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.45;
  }
  .lm-say.quiet {
    color: var(--text-3);
  }
  .lm-say.bad {
    color: var(--danger);
  }
  .lm-say.warn {
    color: var(--warn);
  }
  .lm-acts {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .lm-bar {
    height: 4px;
    overflow: hidden;
    border-radius: 2px;
    background: var(--bg-2);
  }
  .lm-bar span {
    display: block;
    height: 100%;
    background: var(--accent);
    transition: width var(--motion-move) var(--ease);
  }
  .lm-clues {
    display: grid;
    gap: 2px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lm-clue-row {
    display: grid;
    grid-template-columns: 18px 16px minmax(0, auto) minmax(0, 1fr) auto;
    align-items: center;
    gap: 7px;
    width: 100%;
    padding: 4px 8px 4px 5px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
    transition: background var(--motion-hover) var(--ease);
  }
  .lm-clue-row:hover {
    background: color-mix(in srgb, var(--text-1) 6%, transparent);
  }
  .lm-clue-row.on {
    background: color-mix(in srgb, var(--kind) 12%, transparent);
    box-shadow: inset 2px 0 0 var(--kind);
  }
  .lm-clue-n {
    display: grid;
    place-items: center;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: var(--kind);
    color: #111;
    font-size: 10px;
    font-weight: 700;
  }
  .lm-clue-row.none .lm-clue-n {
    background: transparent;
    box-shadow: inset 0 0 0 1.5px var(--kind);
    color: var(--kind);
  }
  .lm-clue-name {
    overflow: hidden;
    color: var(--text-1);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-clue-where {
    overflow: hidden;
    color: var(--text-2);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-clue-far {
    color: var(--text-3);
  }
  .lm-row {
    display: grid;
    grid-template-columns: 52px 1fr;
    align-items: center;
    gap: 8px;
  }
  .lm-name {
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-compass {
    display: grid;
    grid-template-columns: repeat(8, 1fr);
    gap: 3px;
  }
  .lm-compass button,
  .lm-pills button {
    height: 24px;
    padding: 0 6px;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: 11px;
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      border-color var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-compass button {
    padding: 0;
  }
  .lm-pills {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .lm-pills button {
    padding: 0 10px;
    font-size: var(--fs-xs);
  }
  .lm-compass button:hover,
  .lm-pills button:hover {
    color: var(--text-1);
    border-color: var(--border-strong);
  }
  .lm-compass button.on,
  .lm-pills button.on {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .lm-result {
    margin-top: 2px;
    transition: opacity var(--motion-hover) var(--ease);
  }
  /* scored before the last change: the next answer is on its way */
  .lm-result.stale {
    opacity: 0.6;
  }
</style>
