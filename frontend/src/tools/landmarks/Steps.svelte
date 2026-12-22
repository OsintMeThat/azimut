<script>
  /**
   * The side of Landmarks: four numbered steps, each lit once done. Photo lists the clues (or what was
   * traced from above), each switched on or off by its box so the search runs with or without it, a double
   * click asking what it is (ItemPicker), one whose kind the loaded data lacks marked as waiting for its
   * load, and once scored how much each tells with the one hint that would tell more (the coach); then
   * which way the photo may face. Area says what was drawn on the
   * map; Map data says how much the area needs before anything is fetched, loads it on the press and
   * follows it; Results holds the answer, scored again a moment after any clue changes.
   */
  import { lacksText, lostText, sourcesText } from '../../lib/landmarks/api.js';
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import Coach from './Coach.svelte';
  import Results from './Results.svelte';
  import { areaText, DIRECTIONS, facingText, toggleFacing } from '../../lib/horizon/find.js';
  import { BANDS, isDrawn, kindOf, roughDistance, whereText } from '../../lib/landmarks/clues.js';
  import { frameWhere } from '../../lib/landmarks/draw.js';
  import { placeText } from '../../lib/landmarks/sheetScale.js';
  import { placesText, rarityOf, worthRows } from '../../lib/landmarks/coach.js';
  import { wideTop } from '../../lib/landmarks/explain.js';
  import { forgetCounts } from '../../lib/landmarks/tags.js';
  import { cutNote } from '../../lib/landmarks/features.js';
  import { itemName } from '../../lib/landmarks/named.js';
  import PackOffer from './PackOffer.svelte';
  import ItemPicker from './ItemPicker.svelte';
  import { lackingText } from '../../lib/landmarks/features.js';
  import { SCALE_ONLY } from '../../lib/landmarks/above/pattern.js';
  import { radiusText } from '../../lib/landmarks/together.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to lay the plan at a place, `{ lat, lon, heading }`. */
    onlay = () => {},
    /** Asked to look closer at places, `(spots, ids?)`: Results offers it. */
    onlookcloser = null,
    /** Whether Meta's roads join the map data, and the ask to change it. */
    metaRoads = true,
    onmetaroads = null,
  } = $props();

  /** What the coach and the results number and name: every clue in the list's order, or the traced elements. */
  const sent = $derived(search.listed);

  const aboveMode = $derived(search.mode === 'above');
  /** A pattern: things that stand together, no camera, no photo needed. */
  const patternMode = $derived(search.mode === 'pattern');
  /** A ground photo's plan, drawn on the sheet: searched on a press. */
  const planMode = $derived(search.mode === 'ground');
  const pictureDone = $derived((!aboveMode || Boolean(search.picture)) && search.items.length > 0);
  /** What is traced from above, in a line: "2 roads · 1 building · 3 fields". */
  const tracedText = $derived.by(() => {
    const counts = new Map();
    for (const one of search.items) counts.set(one.kind, (counts.get(one.kind) ?? 0) + 1);
    return [...counts].map(([kind, n]) => `${n} ${TRACED[kind]?.[n === 1 ? 0 : 1] ?? (kindOf(kind)?.label ?? kind).toLowerCase()}`).join(' · ');
  });
  const areaDone = $derived(search.areaOk);
  const resultDone = $derived(Boolean(search.result) && !search.stale);

  const estimate = $derived(search.estimate);
  const prepared = $derived(search.prepared);
  const unloaded = $derived(search.unloaded);
  /** Whether what the area loaded lacks is only what the layers show: said of the layers, never of the clues. */
  const layersOnly = $derived.by(() => {
    const lacks = estimate?.lacks;
    const kinds = lacks?.kinds ?? [];
    return Boolean(lacks?.any) && kinds.length > 0 && kinds.every((kind) => search.layersLacking.includes(kind)) && !(lacks.reach_m > 0) && !(lacks.tags ?? []).length;
  });
  /** What the area loaded lacks for the clues as they are now, or for the layers, said when a load gives it. */
  const lacking = $derived(
    layersOnly
      ? `The layers show ${estimate.lacks.kinds.map((kind) => kindOf(kind)?.label?.toLowerCase() ?? kind).join(', ')}, not loaded yet.`
      : lacksText(estimate?.lacks, (kind) => kindOf(kind)?.label?.toLowerCase() ?? kind, { pattern: patternMode })
  );
  /** The press that loads only what is missing, said of a clue, of a pattern's thing or of the layers. */
  const loadMore = $derived(layersOnly ? 'Load what the layers show' : patternMode ? 'Load what the new thing needs' : 'Load what the new clue needs');
  const progress = $derived(prepared?.tiles > 0 ? Math.round((100 * (prepared.done ?? 0)) / prepared.tiles) : 0);

  const sizeText = (mb) => (!(mb > 0) ? 'nothing to fetch' : mb < 1 ? 'under 1 MB' : `${Math.round(mb)} MB`);
  const tilesText = (n) => `${n.toLocaleString('en-US')} tile${n === 1 ? '' : 's'}`;
  const missingText = (missing) => (Array.isArray(missing) ? missing.filter((one) => typeof one === 'string' && one) : []).join(', ');
  const bandText = (clue) =>
    isDrawn(clue) ? '' : Number.isFinite(clue.distance_m) ? roughDistance(clue.distance_m, units) : (BANDS.find((band) => band.id === clue.band)?.label ?? '');
  // from above, an element says where it lies on the frame; a pattern's thing says how many
  const where = (clue) =>
    patternMode
      ? clue.at_least > 1
        ? `at least ${clue.at_least}`
        : ''
      : clue.how === 'frame'
        ? frameWhere(clue)
        : isDrawn(clue)
          ? placeText(clue.shape?.points, units)
          : whereText(clue, search.fov);
  /** What each clue tells once scored, by id: its share of the views it is found in, in words and tone. */
  const worth = $derived(new Map(search.result && !aboveMode ? worthRows(search.result, sent).map((row) => [row.id, row]) : []));
  const offCount = $derived(search.items.filter((one) => one.off).length);
  /** What a clue's eye says when what it shows was cut short (a script at its limit), '' when not. */
  const cutOf = (id) => cutNote(search.featureLayers.find((layer) => layer.ids.includes(id)));
  /** A share in words, as its hover says it: a count of places, never a probability. */
  const viewsText = (told) => placesText(told.share);
  /** Whether the eight directions show: folded to one line ("Facing: any") until it is pressed. */
  let facingOpen = $state(false);

  /** The kinds traced from above, one and many, as the line counts them. */
  const TRACED = {
    road: ['road', 'roads'],
    rail: ['railway', 'railways'],
    water: ['water', 'water'],
    buildings: ['building', 'buildings'],
    field: ['field', 'fields'],
    trees: ['wood', 'woods'],
    vehicle: ['vehicle', 'vehicles'],
    empty: ['empty patch', 'empty patches'],
  };

  /** What a thing the app found on the frame says until the analyst touches it. */
  const FOUND_TITLE = 'Found by the app: check it, fix it or delete it';

  /** The ones whose kind the loaded data lacks: they wait for the next load. */
  const waiting = $derived(new Set(search.waiting));
  /** What waiting says, its weight once weighed. */
  const waitingSay = $derived(lackingText({ megabytes: search.estimate?.lacks?.megabytes }));

  /** The picker on a row double-clicked, under it: `{ id, x, y }`. */
  let asking = $state(null);
  let stepsWidth = $state(0);
  let stepsHeight = $state(0);
  function askRow(event, id) {
    const bounds = event.currentTarget.closest('.lm-steps').getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    search.setFocus(id);
    asking = { id, x: Math.max(0, own.left - bounds.left - 14), y: own.bottom - bounds.top + 60 };
  }
</script>

<div class="lm-steps" bind:clientWidth={stepsWidth} bind:clientHeight={stepsHeight}>
  <ol>
    <li class="lm-step" class:done={pictureDone}>
      <h3><span class="lm-num">1</span>{patternMode ? 'Pattern' : planMode ? 'Plan' : 'Frame'}</h3>
      {#if patternMode && !search.items.length}
        <p class="lm-say">List what stands together, with how close: no camera needed.</p>
      {:else if !search.picture && aboveMode}
        <p class="lm-say">Add the frame first.</p>
      {:else if !search.items.length}
        <p class="lm-say">{aboveMode ? 'Trace the frame’s roads and houses on it: from above, it is a map.' : 'Draw the ground on the sheet as if you flew over it: your road first, then what crosses it, the houses, a minaret.'}</p>
      {:else}
        <p class="lm-say">
          {aboveMode ? `Traced from above: ${tracedText}.` : patternMode ? `${search.items.length} thing${search.items.length === 1 ? '' : 's'}, all within ${radiusText(search.together.radius_m)}` : `${search.clues.length} thing${search.clues.length === 1 ? '' : 's'} on the sheet`}{offCount ? ` · ${offCount} off` : ''}
        </p>
        {#if aboveMode && search.aboveRead.error}<p class="lm-say warn">{search.aboveRead.error}</p>{/if}
        <ul class="lm-clues" aria-label={aboveMode ? 'What was traced' : patternMode ? 'The things' : 'The clues'}>
          {#each search.items as clue, index (clue.id)}
            {@const kind = kindOf(clue.kind)}
            {@const on = clue.id === search.focus}
            {@const told = worth.get(clue.id)}
            {@const name = itemName(clue, kind?.label)}
            <li class="lm-clue" class:on class:off={clue.off} style:--kind={kind?.colour}>
              <input
                type="checkbox"
                checked={!clue.off}
                onchange={(event) => search.setOff(clue.id, !event.currentTarget.checked)}
                aria-label="Search with {aboveMode ? 'element' : patternMode ? 'thing' : 'clue'} {index + 1}, {name}"
                title={clue.off ? 'Left out of the search: tick it to search with it' : 'Untick it to search without it'}
              />
              <button
                type="button"
                class="lm-clue-row"
                class:none={clue.seen === false}
                onclick={() => search.setFocus(clue.id)}
                ondblclick={(event) => askRow(event, clue.id)}
                aria-pressed={on}
                title="Double-click to change what it is"
              >
                <span class="lm-clue-n">{index + 1}</span>
                <span class="lm-clue-glyph"><KindGlyph kind={clue.kind} size={14} /></span>
                <span class="lm-clue-name">{name}{clue.seen === false ? ', none' : ''}</span>
                {#if clue.found}
                  <span class="lm-clue-found" title={FOUND_TITLE}>found</span>
                {/if}
                {#if clue.off}
                  <span class="lm-clue-share quiet">off</span>
                {:else if waiting.has(clue.id)}
                  <span class="lm-clue-share quiet" title={waitingSay}>not loaded</span>
                {:else if told?.share !== null && told?.share !== undefined}
                  {@const rarity = rarityOf(told.share)}
                  <span class="lm-clue-gauge {rarity}" title={viewsText(told)} aria-hidden="true"><i style:width="{Math.round(told.share * 100)}%"></i></span>
                  <span class="lm-clue-share {rarity}" title={told.says || viewsText(told)} aria-label={viewsText(told)}>{rarity === 'nowhere' ? 'none' : rarity}</span>
                {:else}
                  <span class="lm-clue-far">{bandText(clue)}</span>
                {/if}
                {#if where(clue)}<span class="lm-clue-where">{where(clue)}</span>{/if}
              </button>
              <!-- a vehicle gives the scale alone: the map holds none to show -->
              {#if !SCALE_ONLY.includes(clue.kind)}
                <button
                  type="button"
                  class="lm-clue-eye"
                  class:on={search.eyes.includes(clue.id)}
                  aria-pressed={search.eyes.includes(clue.id)}
                  aria-label={clue.kind === 'empty' ? 'Show on the map what it rules out' : `Show every ${name} of the area on the map`}
                  title={waiting.has(clue.id)
                    ? `Its map data is ${waitingSay}`
                    : search.eyes.includes(clue.id)
                      ? 'Shown on the map: press to hide'
                      : search.ready
                        ? 'Show them all on the map, as the map data holds them'
                        : 'Shown on the map once its data is loaded'}
                  onclick={() => search.toggleEye(clue.id)}><Icon name="eye" size={13} /></button
                >
              {/if}
              {#if search.eyes.includes(clue.id) && cutOf(clue.id)}
                <span class="lm-clue-cut" role="note" title={cutOf(clue.id)} aria-label={cutOf(clue.id)}>cut</span>
              {/if}
            </li>
          {/each}
        </ul>
        {#if patternMode}
          <!-- while the top tier is too wide, the one hint stands beside the count in Results -->
          <Coach result={search.result} clues={sent} stale={search.stale} hint={!wideTop(search.result)} />
        {/if}
      {/if}
      {#if planMode}
        <!-- the way the photo faces, folded to one line: any, or the directions ticked -->
        <button
          type="button"
          class="lm-facing"
          aria-expanded={facingOpen}
          onclick={() => (facingOpen = !facingOpen)}
          title="Which way the photo may face"
        >
          <span class="lm-name">Facing:</span>
          <span>{search.facing.length ? facingText(search.facing) : 'any'}</span>
          <Icon name={facingOpen ? 'chevronUp' : 'chevronDown'} size={11} />
        </button>
        {#if facingOpen}
          <div class="lm-compass" role="group" aria-label="Which way the photo may face">
            {#each DIRECTIONS as direction (direction.id)}
              {@const on = search.facing.includes(direction.id)}
              <button type="button" class:on aria-pressed={on} onclick={() => search.setFacing(toggleFacing(search.facing, direction.id))}>{direction.label}</button>
            {/each}
          </div>
        {/if}
      {/if}
    </li>

    <li class="lm-step" class:done={areaDone}>
      <h3><span class="lm-num">2</span>Area</h3>
      {#if search.area.length >= 3}
        <p class="lm-say">{areaText(search.area)}</p>
        {#if search.areaProblem}<p class="lm-say bad">{search.areaProblem}</p>{/if}
      {:else}
        <p class="lm-say">{patternMode ? 'Click each corner of the area on the map, where the things may stand.' : 'Click each corner of the area on the map, where the photo may have been taken.'}</p>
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
        {#if prepared.seen}<p class="lm-say quiet">{prepared.seen}</p>{/if}
        {#if lostText(prepared)}<p class="lm-say quiet">{lostText(prepared)}</p>{/if}
        {#if lacking}
          <p class="lm-say">{lacking}</p>
          <div class="lm-acts">
            <button type="button" class="btn btn-sm" onclick={() => search.prepare()} title="Fetches only the tiles the area loaded does not hold">
              <Icon name="download" size={13} />{loadMore}{estimate.lacks.megabytes > 0 ? ` · ${sizeText(estimate.lacks.megabytes)}` : ''}
            </button>
          </div>
        {/if}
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
          {@render metaSwitch()}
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
          {#if sourcesText(estimate.sources)}<p class="lm-say quiet lm-sources">{sourcesText(estimate.sources)}</p>{/if}
          {#if lostText(estimate)}<p class="lm-say quiet">{lostText(estimate)}</p>{/if}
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
            <Icon name="download" size={13} />{search.failed ? 'Try again' : lacking ? loadMore : 'Load map data'}{estimate && !estimate.error && !estimate.too_big ? ` · ${sizeText(lacking ? estimate.lacks.megabytes : estimate.megabytes)}` : ''}
          </button>
        </div>
        <div class="lm-pills">{@render metaSwitch()}</div>
        <p class="lm-say quiet">Roads, water, buildings and land cover from OpenStreetMap, Overture and ESA WorldCover, kept for next time.</p>
      {/if}
      {#if areaDone}
        <PackOffer area={search.area} tag={search.items.find((one) => one.tag)?.tag ?? null} onchanged={() => {
            forgetCounts();
            search.packChanged();
          }} />
      {/if}
    </li>

    <li class="lm-step" class:done={resultDone}>
      <h3>
        <span class="lm-num">4</span>Results
        {#if search.scoring}
          <span class="lm-busy" role="status">{planMode ? 'Searching…' : 'Scoring…'}</span>
          {#if search.scoreRunsScripts || planMode}
            <button type="button" class="lm-stop" onclick={() => search.stopScoring()} title={planMode ? 'Let this search go' : 'Stop the scripts it runs, and the score with them'}>Stop</button>
          {/if}
        {:else if search.scoreStopped}
          <span class="lm-busy">Stopped</span>
        {/if}
      </h3>
      {#if !search.ready}
        <p class="lm-say">
          {search.loading && search.result
            ? planMode
              ? 'The map data is loading.'
              : 'The map data is loading: the score follows once it is in.'
            : search.result
              ? planMode
                ? 'Searched on data no longer loaded: load it to search again.'
                : 'Scored on data no longer loaded: load it to score again.'
              : patternMode
                ? 'Load the map data to search for the things.'
                : planMode
                  ? 'Load the map data, then search for your plan.'
                  : 'Load the map data to score the clues.'}
        </p>
      {:else if !search.items.length}
        <p class="lm-say">{aboveMode ? 'Trace something on the frame to search.' : patternMode ? 'Add a thing to search for.' : 'Draw something on the sheet to search.'}</p>
      {:else if aboveMode && !search.aboveRead.scale}
        <p class="lm-say">{search.aboveRead.error || 'Say the drone’s height, or trace a house or a road’s width.'}</p>
      {:else if planMode}
        <div class="lm-acts">
          <button type="button" class="btn btn-sm" class:btn-primary={!search.result || search.stale} disabled={search.scoring || (Boolean(search.result) && !search.stale)} onclick={() => search.searchPlan()} title="Find where your plan lies on the map: some seconds, longer for a big area">
            <Icon name="search" size={13} />{search.result ? 'Search again' : 'Search'}
          </button>
          {#if search.result && search.stale}<span class="lm-say quiet">Changed since this search.</span>{/if}
        </div>
      {:else if !search.result && !search.error}
        <p class="lm-say quiet">{aboveMode || patternMode ? 'Searching the area…' : 'Scoring the clues…'}</p>
      {/if}
      {#if search.error}<p class="lm-say bad">{search.error}</p>{/if}
      {#if search.result}
        <div class="lm-result" class:stale={search.stale}>
          <Results
            result={search.result}
            clues={sent}
            selected={search.selected}
            onselect={(value) => search.select(value)}
            {onlay}
            {onlookcloser}
            weaker={search.weaker}
            onweaker={(on) => search.setWeaker(on)}
          />
        </div>
      {/if}
    </li>
  </ol>
  {#if asking}
    <ItemPicker {search} id={asking?.id} x={asking.x} y={asking.y} width={stepsWidth} height={stepsHeight} onclose={() => (asking = null)} />
  {/if}
</div>

{#snippet metaSwitch()}
  <button
    type="button"
    class:on={metaRoads}
    aria-pressed={metaRoads}
    disabled={!onmetaroads}
    title="Adds the roads Meta saw from space, about 2020, that OpenStreetMap lacks, read from rapideditor.org"
    onclick={() => onmetaroads?.(!metaRoads)}>Meta's roads</button
  >
{/snippet}

<style>
  .lm-steps {
    position: relative;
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
    gap: 1px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* one row a clue: its box, then the clue pressed to pick it */
  .lm-clue {
    display: flex;
    align-items: flex-start;
    gap: 4px;
    padding-left: 4px;
    border-radius: var(--r-md);
    transition: background var(--motion-hover) var(--ease);
  }
  .lm-clue:hover {
    background: color-mix(in srgb, var(--text-1) 5%, transparent);
  }
  .lm-clue.on {
    background: color-mix(in srgb, var(--kind) 11%, transparent);
    box-shadow: inset 2px 0 0 var(--kind);
  }
  .lm-clue > input {
    flex: none;
    margin: 8px 2px 0 0;
  }
  /* shown on the map: the eye, apart from the box that says searched with */
  .lm-clue-eye {
    display: grid;
    flex: none;
    place-items: center;
    width: 26px;
    height: 26px;
    margin-top: 1px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
    transition:
      color var(--motion-hover) var(--ease),
      background var(--motion-hover) var(--ease);
  }
  .lm-clue-eye:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-clue-eye.on {
    color: var(--kind);
    background: color-mix(in srgb, var(--kind) 14%, transparent);
  }
  .lm-stop {
    height: 20px;
    padding: 0 7px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    font-size: 11px;
    cursor: pointer;
  }
  /* found by the app, not yet touched by the analyst */
  .lm-clue-found {
    flex: none;
    padding: 0 5px;
    border-radius: 999px;
    background: var(--bg-3);
    color: var(--text-2);
    font-size: 10.5px;
    line-height: 16px;
  }
  .lm-clue-cut {
    flex: none;
    align-self: center;
    color: var(--warn);
    font-size: 10px;
    cursor: help;
  }
  .lm-clue-eye:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lm-clue-row {
    display: grid;
    flex: 1;
    grid-template-columns: 18px 16px minmax(0, 1fr) auto auto;
    grid-template-areas:
      'n glyph name gauge share'
      '. . where where where';
    align-items: center;
    column-gap: 7px;
    row-gap: 1px;
    min-width: 0;
    padding: 5px 8px 5px 2px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
  }
  .lm-clue-row:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lm-clue.off .lm-clue-row {
    opacity: 0.5;
  }
  .lm-clue-n {
    display: grid;
    grid-area: n;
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
  .lm-clue-glyph {
    display: grid;
    grid-area: glyph;
    place-items: center;
  }
  .lm-clue-name {
    grid-area: name;
    overflow: hidden;
    color: var(--text-1);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-clue-where {
    grid-area: where;
    overflow: hidden;
    color: var(--text-2);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-clue-far,
  .lm-clue-share {
    grid-area: share;
    color: var(--text-3);
    font-variant-numeric: tabular-nums;
    text-align: right;
  }
  /* what a clue tells: a small gauge of the views it is found in, the fewer the more it tells */
  .lm-clue-gauge {
    grid-area: gauge;
    width: 44px;
    height: 4px;
    overflow: hidden;
    border-radius: 2px;
    background: var(--bg-3);
  }
  .lm-clue-gauge i {
    display: block;
    height: 100%;
    background: var(--ok);
  }
  .lm-clue-gauge.common i {
    background: var(--text-3);
  }
  .lm-clue-gauge.nowhere i {
    background: var(--warn);
  }
  .lm-clue-share {
    color: var(--text-2);
  }
  .lm-clue-share.rare {
    color: var(--ok);
  }
  .lm-clue-share.nowhere {
    color: var(--warn);
  }
  .lm-clue-share.quiet {
    color: var(--text-3);
    font-style: italic;
  }
  .lm-name {
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-facing {
    display: inline-flex;
    align-items: center;
    justify-self: start;
    gap: 6px;
    height: 24px;
    padding: 0 8px 0 0;
    border: none;
    background: transparent;
    color: var(--text-1);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .lm-facing :global(svg) {
    color: var(--text-2);
  }
  .lm-facing:hover :global(svg) {
    color: var(--text-1);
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
