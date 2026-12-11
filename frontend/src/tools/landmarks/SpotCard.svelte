<script>
  /**
   * One spot of a Landmarks result: where it faces and how many clues it
   * matches, folded, with what the map holds against it named; open once
   * picked, every clue found, against, not on the map here, or checked on the
   * imagery, with why (in the analyst's units) and the source the map has it
   * from, what holds the spot up, and the acts on it (lay the plan there, look
   * closer at what the map cannot tell, add it as a lead or open it in
   * Satellite).
   *
   * A spot of a search from above (`above`) reads by its turn, the metres a
   * pixel spans and the height that gives, and how many traced elements it
   * finds; open, each element with how it fits there. Look closer drapes the
   * frame on the imagery there, so it is always offered.
   *
   * What the search read of the camera there (`spot.fitted`: the lens, the eye's height) is said in a line
   * with Use it, which takes it as said.
   *
   * A spot read where the analyst clicked on the heat (`here`) wears a crosshair for its rank and says so.
   */
  import Icon from '../../components/Icon.svelte';
  import { fmtCoords, prefs } from '../../lib/state.svelte.js';
  import { againstLine, againstOf, clueLines, holdLines, isPatternSpot, pairLines, spotTitle } from '../../lib/landmarks/explain.js';
  import { copyText } from '../../lib/clipboard.js';
  import { aboveAgainst, aboveTitle, elementLines, junctionLines, untracedLine } from '../../lib/landmarks/aboveResults.js';
  import { fittedEyeText, fittedFor, fittedLensText } from '../../lib/landmarks/draw.js';
  import { kindColour } from '../../lib/landmarks/laid.js';
  import { levelLook, LOOKS, tierLook } from '../../lib/landmarks/heat.js';

  let {
    spot,
    /** Its place in the list, 1 for the first. */
    rank,
    clues = [],
    /** Open: its clues and acts show. */
    on = false,
    /** The most clues found at a place with nothing against (`heat.js` `clearBestOf`), for its badge's tier. */
    clearBest = null,
    onselect = () => {},
    onlay = () => {},
    onlead = () => {},
    /** Look closer at the clues the map cannot tell here; none offered when it is not given. */
    onlookcloser = null,
    /** Take what the search read of the camera here as said; none offered when it is not given. */
    onusefitted = null,
    /** What the search was let try of the camera, `{ lens, eye }`: only those readings are said. */
    searched = { lens: true, eye: true },
    /** What the lead press says: `{ label, title, icon }`. */
    action,
    /** A spot of a search from above: `clues` are then the elements traced on the frame. */
    above = false,
    /** From above: the elements left out past the horizon, by id, the kinds not loaded, and the named elements holding nothing here (`{ id, says }`). */
    dropped = [],
    unloaded = [],
    unmatched = [],
    /** From above: where the traced lines meet (`result.junctions`), each said found or missing at the spot. */
    junctions = [],
    /** Read where the analyst clicked on the heat, not one of the spots the search gave. */
    here = false,
  } = $props();

  /** How each state is said to a screen reader, and its mark. */
  const SAID = { found: 'Found', checked: 'Checked on the imagery', against: 'Against', unknown: 'Not on the map here', out: 'Not read', scale: 'Gives the scale', clear: 'Clear on the map' };

  /** A pattern's place: things within a distance, no camera to lay a plan from. */
  const pattern = $derived(isPatternSpot(spot));
  const lines = $derived(
    on
      ? above
        ? [...elementLines(spot, clues, { units: prefs.units, dropped, unloaded, unmatched }), ...junctionLines(spot, junctions, clues)]
        : [...clueLines(spot, clues, prefs.units), ...pairLines(spot, clues, prefs.units)]
      : []
  );
  const holds = $derived(on && !above ? holdLines(spot, rank, clues) : []);
  /** From above with everything traced: what the map draws there that nothing traced holds, against it. */
  const untraced = $derived(on && above ? untracedLine(spot, prefs.units) : '');
  const title = $derived(above ? aboveTitle(spot, prefs.units) : spotTitle(spot));
  /** What the search read of the camera here, in words. */
  const fitted = $derived(above ? null : fittedFor(spot.fitted, searched));
  const fittedSay = $derived(fitted ? [fittedLensText(fitted), fittedEyeText(fitted)].filter(Boolean).join(' · ') : '');
  const against = $derived(above ? aboveAgainst(spot, clues) : againstLine(spot, clues));
  // every spot can be checked on the imagery, a clue found included: confirm it, don't just trust the map
  const closer = $derived(Boolean(onlookcloser));
  const kindOf = (line) => line.kind ?? clues.find((clue) => clue.id === line.id)?.kind;
  /** What the spot finds: its matched clues, or the elements it found from above. */
  const found = $derived(above ? spot.found : spot.matched);
  /** The badge in the colour of the spot's level on the heat: its tier, for a spot that says what is against it. */
  const badge = $derived(
    ((Number.isFinite(spot.against) ? tierLook(againstOf(spot), found, clearBest ?? found) : levelLook(found, spot.of, 1)) ?? LOOKS.at(-1)).colour
  );
</script>

<li class="sc" class:on>
  <button
    type="button"
    class="sc-head"
    aria-expanded={on}
    title={here ? 'Press to let it go' : on ? 'Its clues are open below' : 'Show this spot and why it stands out'}
    onclick={() => onselect()}
  >
    <span class="sc-rank" style:--badge={badge}>{#if here}<Icon name="crosshair" size={12} />{:else}{rank}{/if}</span>
    <span class="sc-text">
      <strong>{title}</strong>
      <small class="sc-sub">
        {#if here}<span class="sc-here">Read where you clicked</span>{/if}
        {#if against}<span class="sc-against" class:clear={!spot.against} dir="auto">{against}</span>{/if}
        <span class="mono sc-where">{fmtCoords(spot.lat, spot.lon)}</span>
      </small>
    </span>
    <Icon name={on ? 'chevronDown' : 'chevronRight'} size={13} />
  </button>
  {#if on}
    <div class="sc-body">
      <ul class="sc-clues" aria-label={above ? 'What was traced, at this spot' : pattern ? 'Things at this place' : 'Clues at this spot'}>
        {#each lines as line (line.id)}
          <li class={line.state} class:pair={line.pair}>
            <span class="sc-mark" role="img" aria-label={SAID[line.state]}>
              {#if line.state === 'checked'}<Icon name="eye" size={12} />{:else if line.ok}<Icon name="check" size={12} />{:else if line.state === 'against'}<Icon
                  name="x"
                  size={12}
                />{:else if line.state === 'out' || line.state === 'scale'}–{:else}?{/if}
            </span>
            {#if line.pair}
              <span class="sc-pair" aria-hidden="true"><Icon name="link" size={11} /></span>
            {:else}
              <span class="sc-dot" style:background={kindColour(kindOf(line))} aria-hidden="true"></span>
            {/if}
            <span class="sc-clue">
              <span class="sc-name" dir="auto">{line.name}</span>
              <small>{line.why}{#if line.origin}<span class="sc-origin">{` · ${line.origin}`}</span>{/if}</small>
            </span>
          </li>
        {/each}
      </ul>
      {#if fittedSay}
        <p class="sc-fitted">
          <span>{fittedSay}</span>
          {#if onusefitted}
            <button type="button" class="btn btn-sm btn-ghost" title="Take what the search read as said: the lens, the eye" onclick={() => onusefitted(fitted)}>Use it</button>
          {/if}
          {#if fitted.says}<small class="sc-fitted-says">{fitted.says}</small>{/if}
        </p>
      {/if}
      {#if untraced}<p class="sc-untraced">{untraced}</p>{/if}
      {#if holds.length}
        <ul class="sc-holds" aria-label="What holds it">
          {#each holds as hold (hold)}<li dir="auto">{hold}</li>{/each}
        </ul>
      {/if}
      <div class="sc-acts">
        {#if !above && !pattern}
          <button type="button" class="btn btn-sm" title="Lay the clues here to check them against the imagery" onclick={() => onlay(spot)}>
            <Icon name="viewCone" size={13} /> Lay the plan here
          </button>
        {/if}
        {#if closer}
          <button
            type="button"
            class="btn btn-sm"
            title={above ? 'Lay the frame on the imagery here to compare' : pattern ? 'Check each thing on the imagery here' : 'Check each clue on the imagery here, those not found first'}
            onclick={() => onlookcloser([spot])}
          >
            <Icon name="zoomInset" size={13} /> Look closer
          </button>
        {/if}
        <!-- where the place goes, and its coordinates copied: kept together on one line -->
        <span class="sc-place">
          <button type="button" class="btn btn-sm btn-ghost" title={action.title} onclick={() => onlead(spot)}>
            <Icon name={action.icon} size={13} />
            {action.label}
          </button>
          <button type="button" class="btn btn-sm btn-ghost sc-copy" title="Copy its coordinates" aria-label="Copy its coordinates" onclick={() => copyText(fmtCoords(spot.lat, spot.lon), { said: 'Coordinates copied' })}>
            <Icon name="copy" size={13} />
          </button>
        </span>
      </div>
    </div>
  {/if}
</li>

<style>
  .sc {
    display: grid;
    border-radius: var(--r-sm);
  }
  .sc.on {
    background: color-mix(in srgb, var(--text-1) 5%, transparent);
  }
  .sc-head {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    padding: 6px 8px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .sc-head:hover {
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
    color: var(--text-1);
  }
  .sc-head:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .sc.on .sc-head {
    color: var(--text-1);
  }
  .sc-rank {
    flex: none;
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--badge);
    color: #0b0d10;
    font-size: 11px;
    font-weight: 700;
  }
  .sc.on .sc-rank {
    box-shadow:
      0 0 0 2px var(--bg-1),
      0 0 0 3.5px var(--badge);
  }
  .sc-text {
    flex: 1;
    min-width: 0;
    display: grid;
  }
  .sc-text strong {
    color: var(--text-1);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  /* what is against it, then where it is, a dot between */
  .sc-sub {
    display: flex;
    min-width: 0;
    gap: 6px;
    overflow: hidden;
    color: var(--text-3);
    font-size: 11px;
    white-space: nowrap;
  }
  .sc-sub > span {
    flex: none;
  }
  .sc-sub > .sc-where {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .sc-sub > span + span::before {
    content: '·';
    margin-right: 6px;
    color: var(--text-3);
  }
  .sc-against {
    color: var(--danger);
  }
  .sc-here {
    color: var(--accent);
  }
  .sc-against.clear {
    color: var(--text-2);
  }
  .sc-body {
    display: grid;
    gap: 8px;
    padding: 2px 8px 10px 38px;
  }
  .sc-clues,
  .sc-untraced {
    margin: 0;
    color: var(--warn);
    font-size: var(--fs-xs);
  }
  .sc-holds {
    display: grid;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .sc-clues li {
    display: flex;
    align-items: baseline;
    gap: 6px;
    color: var(--text-3);
    font-size: var(--fs-xs);
    line-height: 1.4;
  }
  .sc-mark {
    flex: none;
    width: 12px;
    color: var(--text-3);
    text-align: center;
  }
  .sc-clues li.found .sc-mark,
  .sc-clues li.checked .sc-mark,
  .sc-clues li.clear .sc-mark {
    color: var(--ok);
  }
  .sc-clues li.against .sc-mark {
    color: var(--danger);
  }
  .sc-clues li.unknown .sc-mark {
    font-size: 11px;
    font-weight: 600;
  }
  .sc-dot {
    flex: none;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    box-shadow: 0 0 0 1px rgba(11, 13, 16, 0.6);
    transform: translateY(-1px);
  }
  .sc-pair {
    display: grid;
    flex: none;
    place-items: center;
    width: 7px;
    color: var(--text-2);
  }
  .sc-clue {
    display: grid;
    min-width: 0;
  }
  .sc-name {
    color: var(--text-2);
  }
  .sc-clues li.found .sc-name,
  .sc-clues li.checked .sc-name,
  .sc-clues li.against .sc-name {
    color: var(--text-1);
  }
  .sc-clues li.against small {
    color: var(--text-2);
  }
  .sc-clue small {
    color: var(--text-3);
    font-size: 11px;
  }
  .sc-origin {
    opacity: 0.8;
  }
  .sc-holds li {
    padding-left: 8px;
    border-left: 2px solid var(--border);
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.4;
  }
  .sc-acts {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .sc-fitted-says {
    flex-basis: 100%;
    color: var(--text-3);
  }
  .sc-fitted {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .sc-place {
    display: inline-flex;
    gap: 2px;
  }
</style>
