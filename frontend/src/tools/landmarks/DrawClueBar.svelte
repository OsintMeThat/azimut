<script>
  /**
   * The card under the plan for the clue picked. In plain sight: its number and kind (a press changes
   * it, an OpenStreetMap tag included), where it stands, and the two questions that matter most: whether
   * the eye stands on a line drawn, and whether the map may lack it. A clicked clue says how far it
   * stands, near, mid or far, or a distance measured.
   *
   * The rest folds under More, since the plan's knobs and halo do it by hand: how far its middle stands
   * (typed, it is pushed along its rays), a turn about the eye, how loosely it is held, a road's other
   * edge, the stroke kept as drawn, none that way for a click.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import Seg from './Seg.svelte';
  import { bandAt, BANDS, isDrawn, kindOf, MEASURED_MAX, whereText } from '../../lib/landmarks/clues.js';
  import { centroidOf, cleanGive, drawnText, floorOf, GIVE_BOUNDS, takesEdge } from '../../lib/landmarks/draw.js';
  import { FLOORS_MOST, HEIGHT_MOST_M, itemName, namedTitle, rangeText, readRange } from '../../lib/landmarks/named.js';
  import { clueSuggestion } from '../../lib/landmarks/coach.js';
  import { readCounts } from '../../lib/landmarks/tags.js';
  import { lackingText } from '../../lib/landmarks/features.js';
  import { pushShape, turnShape } from '../../lib/landmarks/sketch/edit.js';
  import { HORIZON_NOTES, horizonFromEdges } from '../../lib/landmarks/sketch/ground.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to change the picked clue's kind, from the button pressed. */
    onaskkind = () => {},
  } = $props();

  /** Whether the finer settings show: kept while the tool is open, clue after clue. */
  let more = $state(false);

  const index = $derived(search.clues.findIndex((clue) => clue.id === search.focus));
  const clue = $derived(index >= 0 ? search.clues[index] : null);
  const kind = $derived(clue ? kindOf(clue.kind) : null);
  const named = $derived(clue ? itemName(clue, kind?.label) : '');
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
  const band = $derived(clue && !Number.isFinite(clue.distance_m) ? clue.band : null);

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

  /** Storeys or a height typed as a range ("3", "3–4"): cleared when emptied, left as it was when it does not read. */
  function setRange(key, input) {
    const text = input.value.trim();
    if (!text) return void search.updateClue(clue.id, { [key]: null });
    const range = readRange(text, key === 'floors' ? { whole: true, most: FLOORS_MOST } : { most: HEIGHT_MOST_M });
    if (range) search.updateClue(clue.id, { [key]: range });
    else input.value = rangeText(clue[key]);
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

  const note = $derived(
    !clue
      ? ''
      : clue.off
        ? 'Switched off: it stays drawn and is left out of the search.'
        : search.waiting?.includes(clue.id)
          ? `${kind?.label ?? 'Its kind'} ${lackingText({ megabytes: search.estimate?.lacks?.megabytes })}.`
          : drawn && clue.how === 'photo' && !shape
            ? 'Nothing of it stands on the ground: it is left out of the search and the save.'
            : edgeNote
              ? edgeNote
              : clue.how === 'photo' && !search.camera.horizon
                ? 'Read as from a level camera: set the horizon (H) to read it truer.'
                : ''
  );
  const warn = $derived(Boolean(clue) && !clue.off && ((drawn && clue.how === 'photo' && !shape) || Boolean(edgeNote)));

  /** What tends to go wrong with a clue like this one, offered once; a suggestion put aside stays away for it. */
  let putAside = $state.raw([]);
  /** Whether a country pack covers the loaded area, read only while the pole tag is being offered: null until said. */
  let packHere = $state(null);
  const nearest = $derived(points.length ? Math.min(...points.map(([x, y]) => Math.hypot(x, y))) : null);
  // asked only while the pole tag would be offered: no other clue reads the area's tags for it
  const wantsPack = $derived(search.ready && clueSuggestion(clue, { nearest })?.id === 'pole');
  $effect(() => {
    const id = wantsPack ? search.loadedId : null;
    packHere = null;
    if (!id) return;
    let live = true;
    readCounts(id).then((told) => {
      if (live && told.read) packHere = Boolean(told.pack) && told.pack.state !== 'none';
    });
    return () => (live = false);
  });
  const suggestion = $derived.by(() => {
    const said = clueSuggestion(clue, { nearest, packHere });
    return said && !putAside.includes(`${clue.id}:${said.id}`) ? said : null;
  });
</script>

{#if clue}
  <div class="lm-card" class:off={clue.off} style:--kind={kind?.colour} aria-label="The clue picked">
    <div class="lm-card-head">
      <button type="button" class="lm-card-kind" onclick={onaskkind} title={namedTitle(clue) ? `${namedTitle(clue)}: change what it is` : 'Change what it is'} aria-label="Clue {index + 1}: {named}, change what it is">
        <span class="lm-card-n">{index + 1}</span>
        <KindGlyph kind={clue.kind} size={14} />
        <span class="lm-card-name">{named}</span>
        <Icon name="chevronDown" size={11} />
      </button>
      <span class="lm-card-where" title={drawn ? (clue.how === 'photo' ? 'Read from the photo: it follows the horizon, the eye and the lens' : 'Set on the plan: it stays where the plan holds it') : ''}>
        {drawn ? drawnText(clue, search.view, units) : whereText(clue, search.fov)}
      </span>
      <span class="lm-card-gap"></span>
      <button type="button" class="lm-card-icon" class:on={more} aria-expanded={more} onclick={() => (more = !more)} title={more ? 'Fewer settings' : 'How far, how loosely, and the rest'}>
        <Icon name="sliders" size={13} /><span>More</span>
      </button>
      <button type="button" class="lm-card-icon danger" onclick={() => search.removeClue(clue.id)} title="Delete this clue (Delete)" aria-label="Delete clue {index + 1}">
        <Icon name="trash" size={13} />
      </button>
    </div>

    <div class="lm-card-row">
      {#if !drawn}
        <Seg
          label="How far it stands"
          size="sm"
          options={BANDS.map((one) => ({ id: one.id, label: one.label, title: one.title }))}
          on={(id) => band === id}
          onpick={(id) => search.updateClue(clue.id, { band: id, distance_m: null })}
        />
        <label class="lm-card-field" title="A distance measured on a map or from a known size, in metres">
          <span>or</span>
          <input class="input mono" type="number" min="1" max={MEASURED_MAX} step="10" value={measured} onchange={(event) => setMeasured(event.currentTarget.value)} aria-label="Measured distance in metres" />
          <span>m</span>
        </label>
      {/if}
      {#if drawn && form === 'line'}
        <label class="lm-card-check" title="The eye stands on this line: its way binds the heading">
          <input type="checkbox" checked={clue.on_eye} onchange={(event) => search.updateClue(clue.id, { on_eye: event.currentTarget.checked })} />
          <span>I stand on it</span>
        </label>
      {/if}
      <label class="lm-card-check" title="A miss on the map never counts against a place">
        <input type="checkbox" checked={clue.mapped === 'maybe'} onchange={(event) => search.updateClue(clue.id, { mapped: event.currentTarget.checked ? 'maybe' : 'auto' })} />
        <span>May be missing from the map</span>
      </label>
      {#if clue.kind === 'buildings'}
        <!-- storeys counted on the photo, in plain sight: what a building says most -->
        <label class="lm-card-field" title="Storeys counted on the photo: 3, or 3–4">
          <span>Floors</span>
          <input class="input mono lm-card-range" type="text" inputmode="numeric" value={rangeText(clue.floors)} placeholder="3–4" onchange={(event) => setRange('floors', event.currentTarget)} aria-label="Floors counted on the photo" />
        </label>
      {/if}
    </div>
    {#if suggestion}
      <p class="lm-card-suggest" role="note">
        <span>{suggestion.text}</span>
        <button type="button" class="lm-card-act" onclick={() => search.updateClue(clue.id, suggestion.patch)}>{suggestion.act}</button>
        <button type="button" class="lm-card-x" onclick={() => (putAside = [...putAside, `${clue.id}:${suggestion.id}`])} title="Not this time" aria-label="Put the suggestion aside"><Icon name="x" size={11} /></button>
      </p>
    {/if}

    {#if more}
      <div class="lm-card-more">
        {#if clue.kind === 'buildings'}
          <!-- a height if known: a tall one stands out on the map -->
          <div class="lm-card-row">
            <label class="lm-card-field" title="Its height, if known: 12, or 10–15">
              <span>Height</span>
              <input class="input mono lm-card-range" type="text" inputmode="decimal" value={rangeText(clue.height_m)} placeholder="m" onchange={(event) => setRange('height_m', event.currentTarget)} aria-label="Building height in metres" />
              <span>m</span>
            </label>
          </div>
        {/if}
        {#if drawn}
          <div class="lm-card-row">
            {#if points.length && middle > 0}
              <label class="lm-card-field" title="How far its middle stands: a new distance pushes it along its rays">
                <span>Middle at</span>
                <input class="input mono" type="number" min="1" max="20000" step="5" value={middle} onchange={(event) => setMiddle(event.currentTarget.value)} aria-label="Distance to its middle in metres" />
                <span>m</span>
              </label>
              <span class="lm-card-pair" role="group" aria-label="Turn it about the eye">
                <button type="button" title="Turn it a degree left about the eye (←)" aria-label="Turn left" onclick={() => search.reshape(clue.id, turnShape({ points }, -1).points)}><Icon name="rotateLeft" size={13} /></button>
                <button type="button" title="Turn it a degree right about the eye (→)" aria-label="Turn right" onclick={() => search.reshape(clue.id, turnShape({ points }, 1).points)}><Icon name="rotateRight" size={13} /></button>
              </span>
            {/if}
            <span class="lm-card-field" role="group" aria-label="How loosely it is held">
              <span title="How loosely it is held, the halo on the plan">Held</span>
              <label title="Its bearing, either way">
                ±<input class="input mono" type="number" min="1" max={GIVE_BOUNDS.angle[1]} step="1" value={give.angle} onchange={(event) => setGive('angle', event.currentTarget.value)} aria-label="Bearing give in degrees" />°
              </label>
              <label title="Its distances, times this either way">
                ×<input class="input mono" type="number" min="1.1" max={GIVE_BOUNDS.distance[1]} step="0.1" value={give.distance} onchange={(event) => setGive('distance', event.currentTarget.value)} aria-label="Distance give, times either way" />
              </label>
            </span>
            {#if looser}
              <span class="lm-card-floor" title="A lens picked and the horizon drawn tighten it">at best ±{Math.round(Math.max(floor.angle, give.angle))}° ×{Math.max(floor.distance, give.distance).toFixed(1)}</span>
            {/if}
          </div>
          <div class="lm-card-row">
            {#if takesEdge(clue)}
              {#if clue.trace.edge}
                <button type="button" class="lm-card-button" title="Set the horizon where its two edges meet" onclick={horizonFromRoad}><Icon name="horizon" size={12} />Horizon from its edges</button>
                {#if shape?.width}<span class="lm-card-quiet">{Math.round(shape.width)} m wide</span>{/if}
                <button type="button" class="lm-card-icon" title="Let its other edge go" aria-label="Let its other edge go" onclick={() => search.dropEdge(clue.id)}><Icon name="x" size={11} /></button>
              {:else}
                <button
                  type="button"
                  class="lm-card-button"
                  class:on={search.edging === clue.id}
                  aria-pressed={search.edging === clue.id}
                  title="Draw its other edge on the photo: the two say its width and where the horizon runs"
                  onclick={() => {
                    search.setTool('line');
                    search.setEdging(search.edging === clue.id ? null : clue.id);
                  }}><Icon name="line" size={12} />Other edge</button
                >
              {/if}
            {/if}
            {#if clue.raw}
              <label class="lm-card-check" title="Not straightened or squared">
                <input type="checkbox" checked={!clue.smart} onchange={(event) => search.setTidy(clue.id, !event.currentTarget.checked)} />
                <span>Keep it as drawn</span>
              </label>
            {/if}
          </div>
        {:else}
          <div class="lm-card-row">
            <label class="lm-card-check" title="Nothing of this kind that way: counts only where the map is complete">
              <input type="checkbox" checked={clue.seen === false} onchange={(event) => search.updateClue(clue.id, { seen: !event.currentTarget.checked })} />
              <span>None that way</span>
            </label>
          </div>
        {/if}
      </div>
    {/if}
    {#if note}<p class="lm-card-note" class:warn>{note}</p>{/if}
  </div>
{:else if search.clues.length}
  <div class="lm-card quiet">
    <span class="lm-card-note">Pick a clue to say how far and how loosely it stands.</span>
  </div>
{/if}

<style>
  .lm-card {
    display: flex;
    flex: none;
    flex-direction: column;
    gap: 8px;
    padding: 9px 12px 10px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    box-shadow: inset 3px 0 0 var(--kind, transparent);
    color: var(--text-1);
    font-size: var(--fs-xs);
  }
  .lm-card.off {
    box-shadow: inset 3px 0 0 var(--border-strong);
  }
  .lm-card.quiet {
    flex-direction: row;
  }
  .lm-card-head,
  .lm-card-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 14px;
    min-width: 0;
  }
  .lm-card-head {
    flex-wrap: nowrap;
    gap: 8px;
  }
  .lm-card-gap {
    flex: 1;
  }
  .lm-card-kind {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: 6px;
    height: 28px;
    max-width: 60%;
    padding: 0 9px 0 3px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--bg-2);
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-sm);
    cursor: pointer;
    transition: border-color var(--motion-hover) var(--ease);
  }
  .lm-card-kind:hover {
    border-color: color-mix(in srgb, var(--kind) 60%, var(--border));
  }
  .lm-card-kind :global(svg[data-icon]) {
    color: var(--text-2);
  }
  .lm-card-name {
    overflow: hidden;
    color: var(--text-1);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-card-n {
    display: grid;
    flex: none;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    background: var(--kind);
    color: #111;
    font-size: 11px;
    font-weight: 700;
  }
  .lm-card.off .lm-card-n {
    background: var(--bg-3);
    color: var(--text-2);
  }
  .lm-card-where {
    min-width: 0;
    overflow: hidden;
    color: var(--text-2);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-card-icon {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: 5px;
    height: 26px;
    min-width: 26px;
    justify-content: center;
    padding: 0 7px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-card-icon:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-card-icon.on {
    color: var(--text-1);
    background: var(--bg-3);
  }
  .lm-card-icon.danger:hover {
    color: var(--danger);
    background: var(--danger-soft);
  }
  .lm-card-check {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    color: var(--text-1);
    cursor: pointer;
    user-select: none;
  }
  .lm-card-field {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    color: var(--text-2);
  }
  .lm-card-field label {
    display: inline-flex;
    align-items: center;
    gap: 2px;
  }
  .lm-card-field input {
    width: 70px;
    height: 26px;
    padding: 2px 6px;
    font-size: var(--fs-xs);
  }
  .lm-card-field label input {
    width: 52px;
  }
  .lm-card-more {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding-top: 8px;
    border-top: 1px dashed var(--border);
    animation: lm-card-in var(--motion-pop) var(--ease-out);
  }
  @keyframes lm-card-in {
    from {
      opacity: 0;
    }
  }
  .lm-card-pair {
    display: inline-flex;
    gap: 2px;
  }
  .lm-card-pair button {
    display: grid;
    place-items: center;
    width: 28px;
    height: 26px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .lm-card-pair button:hover {
    color: var(--text-1);
    border-color: var(--border-strong);
  }
  .lm-card-button {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 26px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .lm-card-button:hover {
    border-color: var(--border-strong);
  }
  .lm-card-button.on {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .lm-card-floor {
    color: var(--warn);
  }
  .lm-card-quiet {
    color: var(--text-2);
  }
  .lm-card-note {
    margin: 0;
    color: var(--text-3);
  }
  .lm-card-note.warn {
    color: var(--warn);
  }
  .lm-card-range {
    width: 64px;
  }
  .lm-card-suggest {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-card-act {
    height: 22px;
    padding: 0 8px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .lm-card-act:hover {
    border-color: var(--text-2);
  }
  .lm-card-x {
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border: none;
    background: transparent;
    color: var(--text-3);
    cursor: pointer;
  }
  .lm-card-x:hover {
    color: var(--text-1);
  }
</style>
