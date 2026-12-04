<script>
  /**
   * What a Landmarks search found: how many places stand at each level, the
   * spots that stand out (one open at a time, its clues one by one and what
   * holds it up), the places a single clue keeps down grouped by that clue, then
   * what to keep in mind: the mirrored run, where the map is thin, what a clue
   * said for sure ruled out, the analyst's own checks counted, the sources it ran
   * without, the credits and the time it took. Counts, never a probability.
   *
   * A result that says what the map holds against each place reads in its tiers:
   * nothing against first, by how many clues are found, then one against; the
   * places one clue short say whether the map holds that clue against them or
   * cannot tell, since it may be the one said wrong or missing from the map.
   * Look closer opens the imagery where the map cannot tell, at the best spots,
   * at one, or at the clue a place one short misses (`onlookcloser`).
   *
   * A search from above (a frame seen from a drone, `result.view`) reads its heat
   * as levels of fit against the best place here, its spots by turn, scale and
   * the elements traced; what it says of its scale, the elements past the
   * horizon and the kinds not loaded follow the levels, quietly. Look closer
   * drapes the frame on the imagery, at the best spots or at one.
   *
   * Under the levels, quietly, the clues that line up from most places and so
   * tell little here, when no coach says it. The levels' swatches are the heat's
   * own, so the list is the map's legend too. A spot or a place picked here is the
   * one the map shows (`selected`, a key of `lib/landmarks/spots.js`).
   */
  import Icon from '../../components/Icon.svelte';
  import SpotCard from './SpotCard.svelte';
  import { fmtCoords, prefs } from '../../lib/state.svelte.js';
  import { facingLabel } from '../../lib/map/turnRing.js';
  import {
    allButOneGroups,
    checksLine,
    creditsLine,
    hasUnknown,
    levelLines,
    missingLine,
    mirrorLine,
    mirrorWarns,
    nearLook,
    ruledOutLines,
    tiered,
    tookLine,
    weakLines,
    unloadedLines,
  } from '../../lib/landmarks/explain.js';
  import { clearBestOf, THIN_COLOUR } from '../../lib/landmarks/heat.js';
  import { aboveClearBest, decodeAboveHeat, droppedLine, fitLines, isAbove, scaleLine, unloadedKindsLine } from '../../lib/landmarks/aboveResults.js';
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
  } = $props();

  const picked = $derived(readKey(selected));
  const fromAbove = $derived(isAbove(result));
  const levels = $derived(fromAbove ? fitLines(decodeAboveHeat(result.heat)) : levelLines(result));
  const twoKinds = $derived(tiered(result));
  const clearBest = $derived(fromAbove ? aboveClearBest(result.spots) : clearBestOf(result?.levels));
  /** From above: its scale, what it says, the elements past the horizon and the kinds not loaded, quietly. */
  const aboveNotes = $derived(
    fromAbove
      ? [
          scaleLine(result, prefs.units),
          ...(result.says ?? []).filter((line) => typeof line === 'string').map((line) => line.trim()),
          droppedLine(result.dropped, clues),
          unloadedKindsLine(result.unloaded),
        ].filter(Boolean)
      : []
  );
  const nearAs = $derived({ of: Number(result?.of) || 0, clearBest, tiers: twoKinds });
  const groups = $derived(allButOneGroups(result, clues));
  const mirror = $derived(mirrorLine(result));
  const warns = $derived(mirrorWarns(result));
  const ruled = $derived(ruledOutLines(result, clues));
  const missing = $derived(missingLine(result?.missing));
  const checks = $derived(checksLine(result?.checks_used));
  const credits = $derived(creditsLine(result?.credits));
  const took = $derived(tookLine(result?.took_s));
  // the coach says what each clue tells once the result says it of every clue
  const weak = $derived(Array.isArray(result?.worth) ? [] : weakLines(result));
  const unloaded = $derived(unloadedLines(result));
  const thin = $derived((result?.thin ?? []).filter((line) => typeof line === 'string' && line.trim()));
  /** The best spots the map cannot tell everything of, or from above the best spots: what Look closer opens. */
  const unsure = $derived((result?.spots ?? []).filter((spot) => fromAbove || hasUnknown(spot)).slice(0, CLOSER_SPOTS));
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
        {#each levels as line (line.key)}
          <li class:none={!line.places} class:lit={line.look && line.places}>
            <i class="lr-swatch" class:hollow={!line.look || !line.places} style:--swatch={line.look?.colour ?? 'transparent'} aria-hidden="true"></i>
            <span>{line.text}</span>
          </li>
        {/each}
      </ul>
      <p class="lr-say quiet">
        {fromAbove ? 'Fit against the best place here, not a probability.' : twoKinds ? 'Counts of places, not a probability.' : 'A count of clues matched, not a probability.'}
      </p>
      {#each aboveNotes as line (line)}
        <p class="lr-say quiet lr-above">{line}</p>
      {/each}
      {#each unloaded as line (line)}
        <p class="lr-say lr-unloaded">{line}</p>
      {/each}
      {#each weak as line (line)}
        <p class="lr-say quiet lr-weak">{line}</p>
      {/each}
    </div>

    <div class="lr-head-row">
      <h4 class="lr-head">Spots</h4>
      {#if onlookcloser && unsure.length}
        <button
          type="button"
          class="lr-closer"
          title={`${fromAbove ? 'Lay the frame on the imagery' : 'Check on the imagery what the map cannot tell'} at the best ${unsure.length === 1 ? 'spot' : `${unsure.length} spots`}`}
          onclick={() => onlookcloser(unsure)}
        >
          <Icon name="zoomInset" size={12} />Look closer
        </button>
      {/if}
    </div>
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
            onlay={() => onlay({ lat: spot.lat, lon: spot.lon, heading: spot.heading ?? 0 })}
            onlead={() => onlead(spot)}
            {onlookcloser}
            {action}
            above={fromAbove}
            dropped={fromAbove ? (result.dropped ?? []) : []}
            unloaded={fromAbove ? (result.unloaded ?? []) : []}
          />
        {/each}
      </ol>
    {:else}
      <p class="lr-say">
        {fromAbove ? 'No place fits the layout: check the scale, or widen the area.' : 'No place stands out: loosen a clue, mark one as maybe not mapped, or widen the area.'}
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
                  <span>{Number.isFinite(place.heading) ? `Facing ${facingLabel(place.heading)}` : 'Facing any way'}</span>
                  <small class="mono">{fmtCoords(place.lat, place.lon)}</small>
                </button>
                {#if on}
                  <div class="lr-acts">
                    <button
                      type="button"
                      class="btn btn-sm"
                      title="Lay the clues here to check them against the imagery"
                      onclick={() => onlay({ lat: place.lat, lon: place.lon, heading: place.heading ?? 0 })}
                    >
                      <Icon name="viewCone" size={13} /> Lay the plan here
                    </button>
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

    {#if mirror || thin.length || ruled.length || checks || missing}
      <div class="lr-notes">
        {#if mirror}
          <p class="lr-note" class:warn={warns}>{mirror}</p>
        {/if}
        {#each thin as line (line)}
          <p class="lr-note" style:border-left-color={THIN_COLOUR}>{line}</p>
        {/each}
        {#each ruled as line (line)}
          <p class="lr-note">{line}</p>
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
  .lr-levels li.none {
    color: var(--text-2);
  }
  .lr-levels li.none:not(:first-child) {
    color: var(--text-3);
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
