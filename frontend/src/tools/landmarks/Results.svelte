<script>
  /**
   * What a Landmarks search found: how many places stand at each level, the
   * spots that stand out (one open at a time, its clues one by one), the places a
   * single clue keeps down grouped by that clue, then what to keep in mind: where
   * the map is thin, the analyst's own checks counted, the sources it ran without,
   * the credits and the time it took. Counts, never a probability.
   *
   * A result that says what the map holds against each place reads in its tiers:
   * nothing against first, by how many clues are found, then one against; the
   * places one clue short say whether the map holds that clue against them or
   * cannot tell, since it may be the one said wrong or missing from the map.
   * Look closer opens the imagery where a clue was not found (the map cannot
   * tell, or holds against it), at the best spots, at one, or at the clue a place
   * one short misses (`onlookcloser`); for a pattern, where each thing stands.
   *
   * A search from above (a frame seen from a drone, `result.view`) reads its heat
   * as levels of fit against the best place here, its spots by turn, scale and
   * the elements traced; what it says of its scale, the elements past the
   * horizon and the kinds not loaded follow the levels, quietly. Look closer
   * drapes the frame on the imagery, at the best spots or at one. A click on the
   * map's heat reads the frame there (`result.here`), its card first, open.
   *
   * Under the levels, quietly, the clues that line up from most places and so
   * tell little here, when no coach says it. The levels' swatches are the heat's
   * own, so the list is the map's legend too. A spot or a place picked here is the
   * one the map shows (`selected`, a key of `lib/landmarks/spots.js`).
   */
  import Icon from '../../components/Icon.svelte';
  import SpotCard from './SpotCard.svelte';
  import { fmtCoords, prefs } from '../../lib/state.svelte.js';
  import {
    allButOneGroups,
    checksLine,
    creditsLine,
    isPatternSpot,
    wideTop,
    levelLines,
    missingLine,
    placeWords,
    nearLook,
    tiered,
    tookLine,
    unloadedLines,
  } from '../../lib/landmarks/explain.js';
  import { clearBestOf, THIN_COLOUR } from '../../lib/landmarks/heat.js';
  import { coachHint } from '../../lib/landmarks/coach.js';
  import { aboveClearBest, decodeAboveHeat, droppedLine, fitLines, isAbove, scaleLine, unloadedKindsLine, unmatchedLines } from '../../lib/landmarks/aboveResults.js';
  import { leadAction, leadOrOpen, nearKey, readKey, spotKey } from '../../lib/landmarks/spots.js';

  /** The most spots Look closer opens at once, the best first. */
  const CLOSER_SPOTS = 5;

  let {
    /** The score's answer (the plan's Result JSON), or null. */
    result = null,
    clues = [],
    /** The spot or place picked, a key (`spots.js`), or null. */
    selected = null,
    onselect = () => {},
    /** Lay the plan at a place, facing its way: `{ lat, lon, heading }`. */
    onlay = () => {},
    /** A place as a lead of the scene being geolocated, else opened in Satellite. */
    onlead = leadOrOpen,
    /**
     * Look at the imagery where the map cannot tell: `(spots, ids?)`, the result's spots (or a place one
     * short) best first, `ids` the clues asked of them when it is not every unknown one. None offered when
     * not given.
     */
    onlookcloser = null,
    /** Whether the heat draws its weaker tiers, and the press that changes it. */
    weaker = false,
    onweaker = null,
  } = $props();

  const picked = $derived(readKey(selected));
  const fromAbove = $derived(isAbove(result));
  const levels = $derived(fromAbove ? fitLines(decodeAboveHeat(result.heat)) : levelLines(result));
  const twoKinds = $derived(tiered(result));
  /** A plan drawn from memory: places rank by how well it lies on the map, not by a count. */
  const plan = $derived(Boolean(result?.plan));
  const clearBest = $derived(plan ? null : fromAbove ? aboveClearBest(result.spots) : clearBestOf(result?.levels));
  /**
   * From above: its scale, what it says, the elements past the horizon, the kinds not loaded and the
   * elements whose tag, filter or query holds nothing here, quietly.
   */
  const aboveNotes = $derived(
    fromAbove
      ? [
          scaleLine(result, prefs.units),
          ...(result.says ?? []).filter((line) => typeof line === 'string').map((line) => line.trim()),
          droppedLine(result.dropped, clues),
          unloadedKindsLine(result.unloaded),
          ...unmatchedLines(result.unmatched),
        ].filter(Boolean)
      : []
  );
  const nearAs = $derived({ of: Number(result?.of) || 0, clearBest, tiers: twoKinds });
  const groups = $derived(allButOneGroups(result, clues));
  const missing = $derived(missingLine(result?.missing));
  const checks = $derived(checksLine(result?.checks_used));
  const credits = $derived(creditsLine(result?.credits));
  const took = $derived(tookLine(result?.took_s));
  const unloaded = $derived(unloadedLines(result));
  const thin = $derived((result?.thin ?? []).filter((line) => typeof line === 'string' && line.trim()));
  /** What the search says of itself, a query cut at its limit: each once, never unsaid. */
  const said = $derived([...new Set((result?.said ?? []).filter((line) => typeof line === 'string' && line.trim()))]);
  /** The best spots, what Look closer opens: every clue there checked by eye, those not found first. */
  const best = $derived((result?.spots ?? []).slice(0, CLOSER_SPOTS));
  const pattern = $derived(Number.isFinite(result?.radius_m));
  /** The top tier holds too many places to narrow anything yet: the coach's one hint goes beside the count. */
  const wide = $derived(!fromAbove && wideTop(result));
  const wideHint = $derived(wide ? coachHint(result, clues) : null);
  /** What the lead press says: read on every draw, so it follows the scene being geolocated. */
  const action = $derived(leadAction());

  /** A press on what is open already closes it. */
  function pick(key) {
    onselect(selected === key ? null : key);
  }
</script>

<section class="lr" aria-label="Results">
  {#if result}
    <div class="lr-levels" aria-label="Levels">
      <ul>
        {#each levels as line, index (line.key)}
          {@const drawn = line.look && line.places && (weaker || index === levels.findIndex((one) => one.look && one.places))}
          <li class:none={!line.places} class:lit={drawn} class:faint={line.look && line.places && !drawn}>
            <i class="lr-swatch" class:hollow={!drawn} style:--swatch={line.look?.colour ?? 'transparent'} aria-hidden="true"></i>
            <span>{line.text}</span>
          </li>
        {/each}
      </ul>
      {#if onweaker && levels.filter((line) => line.look && line.places).length > 1}
        <button type="button" class="lr-weaker" aria-pressed={weaker} onclick={() => onweaker(!weaker)} title={weaker ? 'Draw the top tier alone, the imagery showing round it' : 'Draw the weaker tiers on the map too'}
          >{weaker ? 'Top tier only' : 'Show weaker'}</button
        >
      {/if}
      {#if result.tied?.says}
        <p class="lr-say quiet lr-tied">{result.tied.says}</p>
      {/if}
      {#if wide}
        <div class="lr-wide" role="note">
          <p><strong>These clues don’t narrow it yet:</strong> {wideHint ? wideHint.text : 'a rarer clue would.'}</p>
        </div>
      {/if}
      <p class="lr-say quiet">
        {plan ? 'How well your plan lies on the map, not a probability.' : fromAbove ? 'Fit against the best place here, not a probability.' : twoKinds ? 'Counts of places, not a probability.' : 'A count of clues matched, not a probability.'}
      </p>
      {#each aboveNotes as line (line)}
        <p class="lr-say quiet lr-above">{line}</p>
      {/each}
      {#each unloaded as line (line)}
        <p class="lr-say lr-unloaded">{line}</p>
      {/each}
    </div>

    <div class="lr-head-row">
      <h4 class="lr-head">Spots</h4>
      {#if onlookcloser && best.length}
        <button
          type="button"
          class="lr-closer"
          title={`${fromAbove ? 'Lay the frame on the imagery' : 'Check each clue on the imagery, those not found first,'} at the best ${best.length === 1 ? 'spot' : `${best.length} spots`}`}
          onclick={() => onlookcloser(best)}
        >
          <Icon name="zoomInset" size={12} />Look closer
        </button>
      {/if}
    </div>
    {#if fromAbove && result.here}
      <!-- the frame read where the analyst clicked on the heat: its press lets it go -->
      <ol class="lr-spots lr-here" aria-label="Read where you clicked">
        <SpotCard
          spot={result.here}
          rank={0}
          here
          {clues}
          {clearBest}
          on={picked?.list === 'here'}
          onselect={() => onselect(null)}
          onlead={() => onlead(result.here)}
          {onlookcloser}
          {action}
          above
          dropped={result.dropped ?? []}
          unloaded={result.unloaded ?? []}
          unmatched={result.unmatched ?? []}
          junctions={result.junctions ?? []}
        />
      </ol>
    {/if}
    {#if result.spots?.length}
      <ol class="lr-spots">
        {#each result.spots as spot, index (index)}
          <SpotCard
            {spot}
            rank={index + 1}
            {clues}
            {clearBest}
            on={picked?.list === 'spots' && picked.index === index}
            onselect={() => pick(spotKey(index))}
            onlay={() => onlay({ lat: spot.lat, lon: spot.lon, heading: spot.heading ?? 0, ...(spot.drawn ? { drawn: spot.drawn } : {}) })}
            onlead={() => onlead(spot)}
            {onlookcloser}
            {action}
            above={fromAbove}
            dropped={fromAbove ? (result.dropped ?? []) : []}
            unloaded={fromAbove ? (result.unloaded ?? []) : []}
            unmatched={fromAbove ? (result.unmatched ?? []) : []}
            junctions={fromAbove ? (result.junctions ?? []) : []}
          />
        {/each}
      </ol>
    {:else}
      <p class="lr-say">
        {plan
          ? 'No place here holds your plan: draw one more thing, or widen the area.'
          : fromAbove
          ? 'No place fits the layout: check the scale, or widen the area.'
          : 'No place stands out: tick May be missing from the map on a thing, widen the radius or the area.'}
      </p>
    {/if}

    {#if groups.length}
      <h4 class="lr-head">All but one</h4>
      {#each groups as group (group.key)}
        <div class="lr-group">
          <p class="lr-say" dir="auto">{group.text}</p>
          <ul class="lr-near">
            {#each group.places as { place, index } (index)}
              {@const on = picked?.list === 'near' && picked.index === index}
              <li class:on>
                <button type="button" class="lr-near-row" aria-expanded={on} onclick={() => pick(nearKey(index))} title="Show this place on the map">
                  <span class="lr-near-dot" style:--swatch={nearLook(place, nearAs).colour} aria-hidden="true"></span>
                  <span>{placeWords(place)}</span>
                  <small class="mono">{fmtCoords(place.lat, place.lon)}</small>
                </button>
                {#if on}
                  <div class="lr-acts">
                    {#if onlookcloser && group.state && group.missing}
                      <button
                        type="button"
                        class="btn btn-sm"
                        title="Check this clue on the imagery, where it should stand from here"
                        onclick={() => onlookcloser([place], [group.missing])}
                      >
                        <Icon name="zoomInset" size={13} /> Look closer
                      </button>
                    {/if}
                    <button type="button" class="btn btn-sm btn-ghost" title={action.title} onclick={() => onlead(place)}>
                      <Icon name={action.icon} size={13} />
                      {action.label}
                    </button>
                  </div>
                {/if}
              </li>
            {/each}
          </ul>
        </div>
      {/each}
    {/if}

    {#if thin.length || said.length || checks || missing}
      <div class="lr-notes">
        {#each thin as line (line)}
          <p class="lr-note" style:border-left-color={THIN_COLOUR}>{line}</p>
        {/each}
        {#each said as line (line)}
          <p class="lr-note warn lr-said">{line}</p>
        {/each}
        {#if checks}
          <p class="lr-note lr-checks">{checks}</p>
        {/if}
        {#if missing}
          <p class="lr-note warn">{missing}</p>
        {/if}
      </div>
    {/if}

    {#if credits || took}
      <p class="lr-foot">
        {#if took}<span>{took}</span>{/if}
        {#if credits}<span>{credits}</span>{/if}
      </p>
    {/if}
  {/if}
</section>

<style>
  .lr {
    display: grid;
    gap: 10px;
    align-content: start;
  }
  .lr-say {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.45;
  }
  .lr-say.quiet {
    color: var(--text-3);
  }
  .lr-head {
    margin: 4px 0 -4px;
    color: var(--text-3);
    font-size: 10.5px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }
  .lr-levels {
    display: grid;
    gap: 6px;
  }
  .lr-levels ul {
    display: grid;
    gap: 3px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lr-levels li {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--text-1);
    font-size: var(--fs-xs);
    font-variant-numeric: tabular-nums;
  }
  .lr-levels li:not(:first-child) {
    color: var(--text-2);
  }
  .lr-levels li.faint {
    color: var(--text-3);
  }
  .lr-levels li.none {
    color: var(--text-2);
  }
  .lr-levels li.none:not(:first-child) {
    color: var(--text-3);
  }
  .lr-weaker {
    justify-self: start;
    padding: 0;
    border: none;
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    text-decoration: underline;
    text-decoration-color: var(--border-strong);
    text-underline-offset: 3px;
    cursor: pointer;
  }
  .lr-weaker:hover {
    color: var(--text-1);
  }
  .lr-wide {
    padding: 7px 9px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--warn) 8%, transparent);
    box-shadow: inset 2px 0 0 color-mix(in srgb, var(--warn) 70%, transparent);
  }
  .lr-wide p {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.45;
  }
  .lr-wide strong {
    color: var(--text-1);
    font-weight: 600;
  }
  .lr-head-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin: 4px 0 -4px;
  }
  .lr-head-row .lr-head {
    margin: 0;
  }
  .lr-closer {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 22px;
    padding: 0 8px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    box-shadow: inset 0 0 0 1px var(--border);
    color: var(--text-2);
    font: inherit;
    font-size: 11px;
    cursor: pointer;
  }
  .lr-closer:hover {
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
    color: var(--text-1);
  }
  .lr-closer:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lr-note.lr-checks {
    border-left-color: var(--ok);
  }
  .lr-swatch {
    flex: none;
    width: 14px;
    height: 8px;
    border-radius: 1px;
    background: var(--swatch);
  }
  .lr-swatch.hollow {
    background: transparent;
    box-shadow: inset 0 0 0 1px var(--border-strong);
  }
  .lr-spots,
  .lr-near {
    display: grid;
    gap: 2px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  /* the frame read where the analyst clicked, apart from the spots the search gave */
  .lr-here {
    margin-bottom: 6px;
    border-left: 2px solid var(--accent);
  }
  .lr-group {
    display: grid;
    gap: 4px;
  }
  .lr-near li {
    display: grid;
    border-radius: var(--r-sm);
  }
  .lr-near li.on {
    background: color-mix(in srgb, var(--text-1) 5%, transparent);
  }
  .lr-near-row {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 4px 8px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
  }
  .lr-near-row:hover {
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
    color: var(--text-1);
  }
  .lr-near-row:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lr-near-row small {
    margin-left: auto;
    color: var(--text-3);
    font-size: 11px;
  }
  .lr-near-dot {
    flex: none;
    width: 10px;
    height: 10px;
    border: 2px solid var(--swatch);
    border-radius: 50%;
    box-sizing: border-box;
  }
  .lr-acts {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    padding: 2px 8px 8px 26px;
  }
  .lr-notes {
    display: grid;
    gap: 6px;
  }
  .lr-note {
    margin: 0;
    padding: 2px 0 2px 8px;
    border-left: 2px solid var(--border);
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.45;
  }
  .lr-note.warn {
    border-left-color: var(--warn);
  }
  .lr-foot {
    display: grid;
    gap: 2px;
    margin: 0;
    color: var(--text-3);
    font-size: 11px;
    line-height: 1.4;
  }
</style>
