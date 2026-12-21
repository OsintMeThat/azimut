<script>
  /**
   * The card under the sheet for the thing picked, all of it in plain sight: its number and kind (a press
   * changes it, an OpenStreetMap tag included), where it stands and how far, typed when the hand is not
   * enough, whether the camera stands on a line drawn, and whether the map may lack it. A thing pointed at
   * on the photo says how far it stands, near, mid or far, or a distance measured.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import Seg from './Seg.svelte';
  import { bandAt, BANDS, isDrawn, kindOf, MEASURED_MAX, whereText } from '../../lib/landmarks/clues.js';
  import { centroidOf } from '../../lib/landmarks/draw.js';
  import { itemName, namedTitle } from '../../lib/landmarks/named.js';
  import { clueSuggestion } from '../../lib/landmarks/coach.js';
  import { readCounts } from '../../lib/landmarks/tags.js';
  import { lackingText } from '../../lib/landmarks/features.js';
  import { pushShape, turnShape } from '../../lib/landmarks/sketch/edit.js';
  import { placeText } from '../../lib/landmarks/sheetScale.js';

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
  const named = $derived(clue ? itemName(clue, kind?.label) : '');
  const drawn = $derived(clue ? isDrawn(clue) : false);
  const shape = $derived(clue && drawn ? clue.shape : null);
  const points = $derived(shape?.points ?? []);
  const form = $derived(shape?.kind ?? clue?.form);
  const middle = $derived(points.length ? Math.round(Math.hypot(...centroidOf(points))) : 0);
  const measured = $derived(clue && Number.isFinite(clue.distance_m) ? Math.round(clue.distance_m) : '');
  const band = $derived(clue && !Number.isFinite(clue.distance_m) ? clue.band : null);

  function setMiddle(value) {
    const metres = Number(value);
    if (!clue || !(metres > 0) || !(middle > 0)) return;
    search.reshape(clue.id, pushShape({ points }, metres / middle).points);
  }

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
          : ''
  );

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
      <span class="lm-card-where">{drawn ? placeText(points, units) : whereText(clue, search.fov)}</span>
      <span class="lm-card-gap"></span>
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
        <label class="lm-card-check" title="The photo was taken on this road: only places on one are searched">
          <input type="checkbox" checked={clue.on_eye} onchange={(event) => search.updateClue(clue.id, { on_eye: event.currentTarget.checked })} />
          <span>I stand on it</span>
        </label>
      {/if}
      <label class="lm-card-check" title="A miss on the map never counts against a place">
        <input type="checkbox" checked={clue.mapped === 'maybe'} onchange={(event) => search.updateClue(clue.id, { mapped: event.currentTarget.checked ? 'maybe' : 'auto' })} />
        <span>May be missing from the map</span>
      </label>
      {#if clue.raw}
        <label class="lm-card-check" title="Not straightened or squared">
          <input type="checkbox" checked={!clue.smart} onchange={(event) => search.setTidy(clue.id, !event.currentTarget.checked)} />
          <span>Keep it as drawn</span>
        </label>
      {/if}
      {#if drawn && points.length && middle > 0}
        <label class="lm-card-field" title="How far its middle stands: a new distance pushes it along its way">
          <span>Middle at</span>
          <input class="input mono" type="number" min="1" max="20000" step="5" value={middle} onchange={(event) => setMiddle(event.currentTarget.value)} aria-label="Distance to its middle in metres" />
          <span>m</span>
        </label>
        <span class="lm-card-pair" role="group" aria-label="Turn it about the camera">
          <button type="button" title="Turn it a degree left about the camera (←)" aria-label="Turn left" onclick={() => search.reshape(clue.id, turnShape({ points }, -1).points)}><Icon name="rotateLeft" size={13} /></button>
          <button type="button" title="Turn it a degree right about the camera (→)" aria-label="Turn right" onclick={() => search.reshape(clue.id, turnShape({ points }, 1).points)}><Icon name="rotateRight" size={13} /></button>
        </span>
      {/if}
    </div>
    {#if suggestion}
      <p class="lm-card-suggest" role="note">
        <span>{suggestion.text}</span>
        <button type="button" class="lm-card-act" onclick={() => search.updateClue(clue.id, suggestion.patch)}>{suggestion.act}</button>
        <button type="button" class="lm-card-x" onclick={() => (putAside = [...putAside, `${clue.id}:${suggestion.id}`])} title="Not this time" aria-label="Put the suggestion aside"><Icon name="x" size={11} /></button>
      </p>
    {/if}

    {#if note}<p class="lm-card-note">{note}</p>{/if}
  </div>
{:else if search.clues.length}
  <div class="lm-card quiet">
    <span class="lm-card-note">Pick a thing to say what it is and how far it stands.</span>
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
  .lm-card-field input {
    width: 70px;
    height: 26px;
    padding: 2px 6px;
    font-size: var(--fs-xs);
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
  .lm-card-note {
    margin: 0;
    color: var(--text-3);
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
