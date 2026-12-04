<script>
  /**
   * The bar under the plan: the clue picked, edited by number and by word. Its kind; where it stands; for
   * a drawn one how far its middle stands (typed, it is pushed along its rays), a turn about the eye, and
   * how loosely it is held; for a clicked one its band or a measured distance. Then whether the map may
   * miss it, "I stand on it" for a line under the eye, sure for water, and the tidying taken back.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import { bandAt, BANDS, canBeSure, isDrawn, kindOf, MEASURED_MAX, whereText } from '../../lib/landmarks/clues.js';
  import { centroidOf, cleanGive, drawnText, floorOf, GIVE_BOUNDS, MAPPED, takesEdge } from '../../lib/landmarks/draw.js';
  import { pushShape, turnShape } from '../../lib/landmarks/sketch/edit.js';
  import { HORIZON_NOTES, horizonFromEdges } from '../../lib/landmarks/sketch/ground.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to change the picked clue's kind, from the button pressed. */
    onaskkind = () => {},
  } = $props();

  const index = $derived(search.clues.findIndex((clue) => clue.id === search.focus));
  const clue = $derived(index >= 0 ? search.clues[index] : null);
  const kind = $derived(clue ? kindOf(clue.kind) : null);
  const drawn = $derived(clue ? isDrawn(clue) : false);
  const shape = $derived(clue && drawn ? search.shapeOf(clue) : null);
  const points = $derived(shape?.points ?? []);
  const form = $derived(shape?.kind ?? clue?.form);
  const middle = $derived(points.length ? Math.round(Math.hypot(...centroidOf(points))) : 0);
  const give = $derived(cleanGive(clue?.give));
  /** What the photo leaves a clue drawn on it, at least: `{ angle, distance }`, or null. */
  const floor = $derived(clue && drawn ? floorOf(clue, search.view) : null);
  const looser = $derived(Boolean(floor) && (floor.angle > give.angle + 0.5 || floor.distance > give.distance + 0.05));
  const measured = $derived(clue && Number.isFinite(clue.distance_m) ? Math.round(clue.distance_m) : '');

  function setMiddle(value) {
    const metres = Number(value);
    if (!clue || !(metres > 0) || !(middle > 0)) return;
    search.reshape(clue.id, pushShape({ points }, metres / middle).points);
  }

  function setGive(key, value) {
    const number = Number(value);
    if (!clue || !Number.isFinite(number)) return;
    const [low, high] = GIVE_BOUNDS[key];
    search.updateClue(clue.id, { give: { ...give, [key]: Math.min(high, Math.max(low, number)) } });
  }

  /** What the road's two edges said of the horizon, when they could not set it. */
  let edgeNote = $state('');
  function horizonFromRoad() {
    const met = horizonFromEdges(clue.trace.photo, clue.trace.edge, search.aspect, { roll: search.camera.horizon?.roll ?? 0 });
    edgeNote = met.horizon && !met.note ? '' : (HORIZON_NOTES[met.note] ?? '');
    if (met.horizon) search.setHorizon(met.horizon);
  }
  $effect(() => {
    void clue?.id;
    edgeNote = '';
  });

  function setMeasured(value) {
    const metres = Number(value);
    const distance = value === '' || !(metres > 0) ? null : Math.min(MEASURED_MAX, metres);
    search.updateClue(clue.id, distance === null ? { distance_m: null } : { distance_m: distance, band: bandAt(distance) });
  }
</script>

{#if clue}
  <div class="db" style:--kind={kind?.colour} aria-label="The clue picked">
    <div class="db-row">
      <button type="button" class="db-who" onclick={onaskkind} title="Change what it is" aria-label="Clue {index + 1}: {kind?.label}, change what it is">
        <span class="db-n">{index + 1}</span>
        <KindGlyph kind={clue.kind} size={14} />
        <span>{kind?.label}</span>
        <Icon name="chevronDown" size={11} />
      </button>
      <span class="db-where">{drawn ? drawnText(clue, search.view, units) : whereText(clue, search.fov)}</span>
      {#if drawn}
        <span class="db-from" title={clue.how === 'photo' ? 'It follows the horizon, the eye and the lens' : 'It stays where the plan holds it'}>
          {clue.how === 'photo' ? 'Read from the photo' : 'Set on the plan'}
        </span>
      {/if}
      <span class="db-gap"></span>
      <button type="button" class="db-x" onclick={() => search.removeClue(clue.id)} title="Delete this clue (Delete)" aria-label="Delete clue {index + 1}">
        <Icon name="trash" size={13} />
      </button>
    </div>

    {#if drawn}
      <div class="db-row">
        {#if points.length && middle > 0}
          <label class="db-field" title="How far its middle stands: a new distance pushes it along its rays">
            <span>Middle at</span>
            <input class="input mono" type="number" min="1" max="20000" step="5" value={middle} onchange={(event) => setMiddle(event.currentTarget.value)} aria-label="Distance to its middle in metres" />
            <span>m</span>
          </label>
          <div class="db-pair" role="group" aria-label="Turn it about the eye">
            <button type="button" title="Turn it a degree left about the eye (←)" aria-label="Turn left" onclick={() => search.reshape(clue.id, turnShape({ points }, -1).points)}><Icon name="rotateLeft" size={13} /></button>
            <button type="button" title="Turn it a degree right about the eye (→)" aria-label="Turn right" onclick={() => search.reshape(clue.id, turnShape({ points }, 1).points)}><Icon name="rotateRight" size={13} /></button>
          </div>
        {/if}
        <div class="db-field" role="group" aria-label="How loosely it is held">
          <span title="How loosely it is held, the halo on the plan">Give</span>
          <label title="Its bearing, either way">
            ±<input class="input mono" type="number" min="1" max={GIVE_BOUNDS.angle[1]} step="1" value={give.angle} onchange={(event) => setGive('angle', event.currentTarget.value)} aria-label="Bearing give in degrees" />°
          </label>
          <label title="Its distances, times this either way">
            ×<input class="input mono small" type="number" min="1.1" max={GIVE_BOUNDS.distance[1]} step="0.1" value={give.distance} onchange={(event) => setGive('distance', event.currentTarget.value)} aria-label="Distance give, times either way" />
          </label>
          {#if looser}
            <span class="db-floor" title="A lens picked and the horizon drawn tighten it">at best ±{Math.round(Math.max(floor.angle, give.angle))}° ×{Math.max(floor.distance, give.distance).toFixed(1)}</span>
          {/if}
        </div>
        {#if takesEdge(clue)}
          <div class="db-pills" role="group" aria-label="The road’s edges">
            {#if clue.trace.edge}
              <button type="button" title="Set the horizon where its two edges meet" onclick={horizonFromRoad}><Icon name="horizon" size={12} />Horizon from its edges</button>
              <button type="button" title="Let its other edge go" aria-label="Let its other edge go" onclick={() => search.dropEdge(clue.id)}><Icon name="x" size={11} /></button>
              {#if shape?.width}<span class="db-width">{Math.round(shape.width)} m wide</span>{/if}
            {:else}
              <button
                type="button"
                class:on={search.edging === clue.id}
                aria-pressed={search.edging === clue.id}
                title="Draw its other edge on the photo: the two say its width and where the horizon runs"
                onclick={() => {
                  search.setTool('line');
                  search.setEdging(search.edging === clue.id ? null : clue.id);
                }}><Icon name="line" size={12} />Other edge</button
              >
            {/if}
          </div>
        {/if}
        {#if clue.raw}
          <div class="db-pills" role="group" aria-label="Tidied or as drawn">
            <button type="button" class:on={clue.smart} aria-pressed={clue.smart} title="Straightened or squared" onclick={() => search.setTidy(clue.id, true)}>Tidied</button>
            <button type="button" class:on={!clue.smart} aria-pressed={!clue.smart} title="Kept as the hand drew it" onclick={() => search.setTidy(clue.id, false)}>As drawn</button>
          </div>
        {/if}
      </div>
    {:else}
      <div class="db-row">
        <div class="db-pills" role="group" aria-label="How far it stands">
          {#each BANDS as band (band.id)}
            {@const on = !Number.isFinite(clue.distance_m) && clue.band === band.id}
            <button type="button" class:on aria-pressed={on} title={band.title} onclick={() => search.updateClue(clue.id, { band: band.id, distance_m: null })}>{band.label}</button>
          {/each}
        </div>
        <label class="db-field" title="A distance measured on a map or from a known size, in metres">
          <input class="input mono" type="number" min="1" max={MEASURED_MAX} step="10" placeholder="Measured" value={measured} onchange={(event) => setMeasured(event.currentTarget.value)} aria-label="Measured distance in metres" />
          <span>m</span>
        </label>
        <div class="db-pills" role="group" aria-label="What it says">
          <button type="button" class:on={clue.seen === false} aria-pressed={clue.seen === false} title="Counts only where the map is complete" onclick={() => search.updateClue(clue.id, { seen: clue.seen === false })}
            >None that way</button
          >
        </div>
      </div>
    {/if}

    <div class="db-row">
      <div class="db-seg" role="group" aria-label="On the map?">
        {#each MAPPED as mode (mode.id)}
          {@const on = (clue.mapped ?? 'auto') === mode.id}
          <button type="button" class:on aria-pressed={on} title={mode.title} onclick={() => search.updateClue(clue.id, { mapped: mode.id })}>{mode.label}</button>
        {/each}
      </div>
      {#if drawn && form === 'line'}
        <div class="db-pills">
          <button type="button" class:on={clue.on_eye} aria-pressed={clue.on_eye} title="The eye stands on this line: its way binds the heading" onclick={() => search.updateClue(clue.id, { on_eye: !clue.on_eye })}
            ><Icon name="pin" size={12} />I stand on it</button
          >
        </div>
      {/if}
      {#if canBeSure(clue.kind)}
        <div class="db-pills">
          <button type="button" class:on={clue.sure} aria-pressed={clue.sure} title="Places with no water there are ruled out" onclick={() => search.updateClue(clue.id, { sure: !clue.sure })}>Sure</button>
        </div>
      {/if}
    </div>
    {#if drawn && clue.how === 'photo' && !shape}
      <p class="db-note warn">Nothing of it stands on the ground: it is left out of the search and the save.</p>
    {:else if edgeNote}
      <p class="db-note warn">{edgeNote}</p>
    {:else if clue.how === 'photo' && !search.camera.horizon}
      <p class="db-note">Read as from a level camera: set the horizon (H) to read it truer.</p>
    {/if}
  </div>
{:else if search.clues.length}
  <div class="db quiet">
    <span class="db-note">Pick a clue to say how far and how loosely it stands.</span>
  </div>
{/if}

<style>
  .db {
    display: flex;
    flex-direction: column;
    gap: 7px;
    padding: 8px 10px 9px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    box-shadow: inset 3px 0 0 var(--kind, transparent);
    color: var(--text-1);
  }
  .db.quiet {
    flex-direction: row;
  }
  .db-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 10px;
    min-width: 0;
  }
  .db-gap {
    flex: 1;
  }
  .db-who {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 26px;
    padding: 0 8px 0 3px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: transparent;
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .db-who:hover {
    border-color: color-mix(in srgb, var(--kind) 50%, var(--border));
  }
  .db-who span:not(.db-n) {
    color: var(--text-1);
    font-weight: 600;
  }
  .db-who :global(svg[data-icon]) {
    color: var(--text-2);
  }
  .db-n {
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--kind);
    color: #111;
    font-size: 11px;
    font-weight: 700;
  }
  .db-where {
    min-width: 0;
    overflow: hidden;
    color: var(--text-2);
    font-size: var(--fs-xs);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .db-from {
    padding: 1px 7px;
    border-radius: var(--r-sm);
    background: var(--bg-2);
    color: var(--text-2);
    font-size: 11px;
    white-space: nowrap;
  }
  .db-x {
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .db-x:hover {
    color: var(--danger);
    background: var(--danger-soft);
  }
  .db-field {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .db-field label {
    display: inline-flex;
    align-items: center;
    gap: 2px;
  }
  .db-field input {
    width: 72px;
    height: 26px;
    padding: 2px 6px;
    font-size: var(--fs-xs);
  }
  .db-field input.small,
  .db-field label input {
    width: 54px;
  }
  .db-width {
    align-self: center;
    color: var(--text-2);
    font-size: 11px;
  }
  .db-note.warn {
    color: var(--warn);
  }
  .db-floor {
    color: var(--warn);
    font-size: 11px;
  }
  .db-pair,
  .db-pills,
  .db-seg {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .db-pair button {
    display: grid;
    place-items: center;
    width: 28px;
    height: 26px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .db-pair button:hover {
    color: var(--text-1);
    border-color: var(--border-strong);
  }
  .db-pills button,
  .db-seg button {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 26px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: 13px;
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      border-color var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  /* the three map modes read as one choice */
  .db-seg {
    gap: 0;
  }
  .db-seg button {
    border-radius: 0;
  }
  .db-seg button + button {
    margin-left: -1px;
  }
  .db-seg button:first-child {
    border-radius: 13px 0 0 13px;
  }
  .db-seg button:last-child {
    border-radius: 0 13px 13px 0;
  }
  .db-pills button:hover,
  .db-seg button:hover {
    color: var(--text-1);
    border-color: var(--border-strong);
  }
  .db-pills button.on,
  .db-seg button.on {
    position: relative;
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .db-note {
    margin: 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
</style>
