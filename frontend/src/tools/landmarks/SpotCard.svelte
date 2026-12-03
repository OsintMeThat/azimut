<script>
  /**
   * One spot of a Landmarks result: where it faces and how many clues it
   * matches, folded; open once picked, every clue found or not with why (in the
   * analyst's units) and the source the map has it from, what holds the spot up,
   * and the two acts on it (lay the plan there, add it as a lead or open it in
   * Satellite).
   */
  import Icon from '../../components/Icon.svelte';
  import { fmtCoords, prefs } from '../../lib/state.svelte.js';
  import { clueLines, holdLines, spotTitle } from '../../lib/landmarks/explain.js';
  import { kindColour } from '../../lib/landmarks/laid.js';
  import { levelLook, LOOKS } from '../../lib/landmarks/heat.js';

  let {
    spot,
    /** Its place in the list, 1 for the first. */
    rank,
    clues = [],
    /** Open: its clues and acts show. */
    on = false,
    onselect = () => {},
    onlay = () => {},
    onlead = () => {},
    /** What the lead press says: `{ label, title, icon }`. */
    action,
  } = $props();

  const lines = $derived(on ? clueLines(spot, clues, prefs.units) : []);
  const holds = $derived(on ? holdLines(spot, rank, clues) : []);
  const kindOf = (id) => clues.find((clue) => clue.id === id)?.kind;
  /** The badge in the colour of the spot's level on the heat. */
  const badge = $derived((levelLook(spot.matched, spot.of, 1) ?? LOOKS.at(-1)).colour);
</script>

<li class="sc" class:on>
  <button
    type="button"
    class="sc-head"
    aria-expanded={on}
    title={on ? 'Its clues are open below' : 'Show this spot and why it stands out'}
    onclick={() => onselect()}
  >
    <span class="sc-rank" style:--badge={badge}>{rank}</span>
    <span class="sc-text">
      <strong>{spotTitle(spot)}</strong>
      <small class="mono">{fmtCoords(spot.lat, spot.lon)}</small>
    </span>
    <Icon name={on ? 'chevronDown' : 'chevronRight'} size={13} />
  </button>
  {#if on}
    <div class="sc-body">
      <ul class="sc-clues" aria-label="Clues at this spot">
        {#each lines as line (line.id)}
          <li class:ok={line.ok}>
            <span class="sc-mark" role="img" aria-label={line.ok ? 'Found' : 'Not found'}>
              {#if line.ok}<Icon name="check" size={12} />{:else}–{/if}
            </span>
            <span class="sc-dot" style:background={kindColour(kindOf(line.id))} aria-hidden="true"></span>
            <span class="sc-clue">
              <span class="sc-name" dir="auto">{line.name}</span>
              <small>{line.why}{#if line.origin}<span class="sc-origin">{` · ${line.origin}`}</span>{/if}</small>
            </span>
          </li>
        {/each}
      </ul>
      {#if holds.length}
        <ul class="sc-holds" aria-label="What holds it">
          {#each holds as hold (hold)}<li dir="auto">{hold}</li>{/each}
        </ul>
      {/if}
      <div class="sc-acts">
        <button type="button" class="btn btn-sm" title="Lay the clues here to check them against the imagery" onclick={() => onlay(spot)}>
          <Icon name="viewCone" size={13} /> Lay the plan here
        </button>
        <button type="button" class="btn btn-sm btn-ghost" title={action.title} onclick={() => onlead(spot)}>
          <Icon name={action.icon} size={13} />
          {action.label}
        </button>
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
  .sc-text small {
    color: var(--text-3);
    font-size: 11px;
  }
  .sc-body {
    display: grid;
    gap: 8px;
    padding: 2px 8px 10px 38px;
  }
  .sc-clues,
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
  .sc-clues li.ok .sc-mark {
    color: var(--ok);
  }
  .sc-dot {
    flex: none;
    width: 7px;
    height: 7px;
    border-radius: 50%;
    box-shadow: 0 0 0 1px rgba(11, 13, 16, 0.6);
    transform: translateY(-1px);
  }
  .sc-clue {
    display: grid;
    min-width: 0;
  }
  .sc-name {
    color: var(--text-2);
  }
  .sc-clues li.ok .sc-name {
    color: var(--text-1);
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
</style>
