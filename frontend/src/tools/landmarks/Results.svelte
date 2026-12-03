<script>
  /**
   * What a Landmarks search found: how many places match each number of clues,
   * the spots that stand out (one open at a time, its clues one by one and what
   * holds it up), the places one clue short grouped by the clue they miss, then
   * what to keep in mind: the mirrored run, where the map is thin, what a clue
   * said for sure ruled out, the sources it ran without, the credits and the
   * time it took. Counts, never a probability.
   *
   * Under the levels, quietly, the clues that line up from most places and so
   * tell little here. The levels' swatches are the heat's own, so the list is the map's legend too.
   * A spot or a place picked here is the one the map shows (`selected`, a key of
   * `lib/landmarks/spots.js`).
   */
  import Icon from '../../components/Icon.svelte';
  import SpotCard from './SpotCard.svelte';
  import { fmtCoords } from '../../lib/state.svelte.js';
  import { facingLabel } from '../../lib/map/turnRing.js';
  import {
    allButOneGroups,
    creditsLine,
    levelLines,
    missingLine,
    mirrorLine,
    mirrorWarns,
    ruledOutLines,
    tookLine,
    weakLines,
    unloadedLines,
  } from '../../lib/landmarks/explain.js';
  import { heatLegend, LOOKS, THIN_COLOUR } from '../../lib/landmarks/heat.js';
  import { leadAction, leadOrOpen, nearKey, readKey, spotKey } from '../../lib/landmarks/spots.js';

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
  } = $props();

  const picked = $derived(readKey(selected));
  const levels = $derived(levelLines(result));
  const drawn = $derived(new Map(heatLegend(result?.levels, result?.of ?? 0).map((entry) => [entry.matched, entry])));
  const groups = $derived(allButOneGroups(result, clues));
  const mirror = $derived(mirrorLine(result));
  const warns = $derived(mirrorWarns(result));
  const ruled = $derived(ruledOutLines(result, clues));
  const missing = $derived(missingLine(result?.missing));
  const credits = $derived(creditsLine(result?.credits));
  const took = $derived(tookLine(result?.took_s));
  const weak = $derived(weakLines(result));
  const unloaded = $derived(unloadedLines(result));
  const thin = $derived((result?.thin ?? []).filter((line) => typeof line === 'string' && line.trim()));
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
        {#each levels as line (line.text)}
          {@const look = drawn.get(line.matched)}
          <li class:none={!line.places}>
            <i class="lr-swatch" class:hollow={!look || !line.places} style:--swatch={look?.colour ?? 'transparent'} aria-hidden="true"></i>
            <span>{line.text}</span>
          </li>
        {/each}
      </ul>
      <p class="lr-say quiet">A count of clues matched, not a probability.</p>
      {#each unloaded as line (line)}
        <p class="lr-say lr-unloaded">{line}</p>
      {/each}
      {#each weak as line (line)}
        <p class="lr-say quiet lr-weak">{line}</p>
      {/each}
    </div>

    <h4 class="lr-head">Spots</h4>
    {#if result.spots?.length}
      <ol class="lr-spots">
        {#each result.spots as spot, index (index)}
          <SpotCard
            {spot}
            rank={index + 1}
            {clues}
            on={picked?.list === 'spots' && picked.index === index}
            onselect={() => pick(spotKey(index))}
            onlay={() => onlay({ lat: spot.lat, lon: spot.lon, heading: spot.heading ?? 0 })}
            onlead={() => onlead(spot)}
            {action}
          />
        {/each}
      </ol>
    {:else}
      <p class="lr-say">No place stands out: check the bands and the sides, or widen the area.</p>
    {/if}

    {#if groups.length}
      <h4 class="lr-head">All but one</h4>
      {#each groups as group (group.missing)}
        <div class="lr-group">
          <p class="lr-say" dir="auto">{group.text}</p>
          <ul class="lr-near">
            {#each group.places as { place, index } (index)}
              {@const on = picked?.list === 'near' && picked.index === index}
              <li class:on>
                <button type="button" class="lr-near-row" aria-expanded={on} onclick={() => pick(nearKey(index))} title="Show this place on the map">
                  <span class="lr-near-dot" style:--swatch={LOOKS[1].colour} aria-hidden="true"></span>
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

    {#if mirror || thin.length || ruled.length || missing}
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
