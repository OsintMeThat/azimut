<script>
  /**
   * A pattern, in the plan's place: what stands together, no camera needed. Each thing is one of the eight
   * kinds or an OpenStreetMap tag (the picker's, More precise included), at least so many of a thing counted
   * one by one (a minaret, a tower, a building) once its "+" is pressed, the map
   * maybe lacking it; all stand within one radius, dragged on a slider or said in words (next to, near, in
   * sight); pairs may be held nearer than the rest, in metres or in the same words. A press on a thing's
   * name, or a double click on its row, changes what it is (ItemPicker, as everywhere); the list on the right
   * switches each on or off and shows it on the map.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import KindPicker from './KindPicker.svelte';
  import ItemPicker from './ItemPicker.svelte';
  import QueryPaste from './QueryPaste.svelte';
  import { kindOf } from '../../lib/landmarks/clues.js';
  import { kindForTag } from '../../lib/landmarks/tags.js';
  import { itemName, namedOf, namedTitle } from '../../lib/landmarks/named.js';
  import { AT_LEAST_MAX, COUNTED, DISTANCE_PRESETS, ITEMS_MAX, RADIUS_STEPS, radiusStep, radiusText } from '../../lib/landmarks/together.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** Asked to choose a photo, kept beside the pattern for reference. */
    onchoose = () => {},
  } = $props();

  let width = $state(0);
  let height = $state(0);
  /** The picker, open under the button pressed: `{ x, y, change? }`. */
  let asking = $state(null);

  const items = $derived(search.together.items);
  const nameOf = (item) => itemName(item, kindOf(item.kind)?.label ?? item.kind);
  const numberOf = (id) => items.findIndex((one) => one.id === id) + 1;
  function ask(event, change = null) {
    const bounds = event.currentTarget.closest('.lm-pattern').getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    asking = { x: own.left - bounds.left - 14, y: own.bottom - bounds.top + 60, change };
  }

  /** A thing added, of a kind or named by a tag. */
  function picked(kind, named = {}) {
    const was = asking;
    asking = null;
    if (was && !was.change) search.addThing(kind, named);
  }

  /** The script editor opened: Use as a thing adds the query to the pattern. */
  function script() {
    search.openScript({ query: '', kind: null, onuse: ({ kind, query }) => search.addThing(kind, { query }) });
  }
  /** A query pasted from Overpass Turbo, open under the list. */
  let pasting = $state(false);

  /** A pair's distance typed: an empty or a nought one is no distance, and leaves the one there was. */
  function setWithin(index, input) {
    const metres = Number(input.value);
    if (input.value === '' || !(metres > 0)) {
      input.value = String(search.together.pairs[index]?.within_m ?? '');
      return;
    }
    search.setPair(index, { within_m: metres });
  }

  function setAtLeast(id, value) {
    const n = Math.round(Number(value));
    search.updateClue(id, { at_least: Number.isFinite(n) && n > 1 ? Math.min(AT_LEAST_MAX, n) : null });
  }
</script>

{#snippet presets(current, choose, what)}
  <span class="lm-pattern-presets" role="group" aria-label={what}>
    {#each DISTANCE_PRESETS as preset (preset.metres)}
      <button type="button" class="lm-pattern-preset" class:on={current === preset.metres} aria-pressed={current === preset.metres} onclick={() => choose(preset.metres)}>
        {preset.label} <span class="mono">{radiusText(preset.metres)}</span>
      </button>
    {/each}
  </span>
{/snippet}

<div class="lm-pattern dark-surface" role="group" aria-label="What stands together" bind:clientWidth={width} bind:clientHeight={height}>
  <div class="lm-pattern-scroll">
    <div class="lm-pattern-head">
      <p class="lm-pattern-say">Pattern: what stands together, no camera needed.</p>
      {#if !search.picture}
        <button type="button" class="lm-pattern-photo" onclick={onchoose} title="A photo beside the pattern, to look at while listing"><Icon name="image" size={13} />Add a photo</button>
      {/if}
    </div>

    <ol class="lm-pattern-items" aria-label="The things">
      {#each items as item, index (item.id)}
        {@const kind = kindOf(item.kind)}
        <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
        <li
          class="lm-pattern-item"
          class:on={item.id === search.focus}
          class:off={item.off}
          style:--kind={kind?.colour}
          ondblclick={(event) => {
            // a double click on a field or a box is the field's own
            if (event.target?.closest?.('input, select, label')) return;
            const button = event.currentTarget.querySelector('.lm-pattern-kind');
            if (button) ask({ currentTarget: button }, item.id);
          }}
        >
          <button type="button" class="lm-pattern-kind" onclick={(event) => ask(event, item.id)} title={namedTitle(item) ? `${namedTitle(item)}: change what it is` : 'Change what it is'} aria-label="Thing {index + 1}: {nameOf(item)}, change what it is">
            <span class="lm-pattern-n">{index + 1}</span>
            <KindGlyph kind={item.kind} size={14} />
            <span class="lm-pattern-name">{nameOf(item)}</span>
            <Icon name="chevronDown" size={11} />
          </button>
          <span class="lm-pattern-opts">
            {#if COUNTED.has(item.kind) && item.at_least > 1}
              <label class="lm-pattern-least" title="How many of it stand there, at least">
                <span>at least</span>
                <input class="input mono" type="number" min="1" max={AT_LEAST_MAX} step="1" value={item.at_least} onchange={(event) => setAtLeast(item.id, event.currentTarget.value)} aria-label="At least how many of thing {index + 1}" />
              </label>
            {:else if COUNTED.has(item.kind)}
              <button type="button" class="lm-pattern-more" onclick={() => setAtLeast(item.id, 2)} title="Several of it stand there" aria-label="More than one of thing {index + 1}"><Icon name="plus" size={12} /></button>
            {/if}
            <label class="lm-pattern-check" title="A miss on the map never counts against a place">
              <input type="checkbox" checked={item.mapped === 'maybe'} onchange={(event) => search.updateClue(item.id, { mapped: event.currentTarget.checked ? 'maybe' : 'auto' })} />
              <span>May be missing</span>
            </label>
          </span>
          <button type="button" class="lm-pattern-x" onclick={() => search.removeClue(item.id)} title="Take it out of the pattern" aria-label="Delete thing {index + 1}"><Icon name="trash" size={13} /></button>
        </li>
      {/each}
    </ol>
    <div class="lm-pattern-adds">
      <button type="button" class="lm-pattern-add" disabled={items.length >= ITEMS_MAX} onclick={(event) => ask(event)}><Icon name="plus" size={13} />Add a thing</button>
      <button type="button" class="lm-pattern-add quiet" onclick={() => (pasting = !pasting)} aria-expanded={pasting} title="Read a query from Overpass Turbo as things and pairs"><Icon name="clipboard" size={12} />Paste an Overpass query</button>
      <button type="button" class="lm-pattern-add quiet" disabled={items.length >= ITEMS_MAX} onclick={() => script()} title="A whole Overpass query, guided or written by hand, as one thing"><Icon name="text" size={12} />Script…</button>
    </div>
    {#if pasting}
      <QueryPaste {search} onclose={() => (pasting = false)} />
    {/if}

    <div class="lm-pattern-radius">
      <span class="lm-pattern-label">All within</span>
      <input
        type="range"
        min="0"
        max={RADIUS_STEPS.length - 1}
        step="1"
        value={radiusStep(search.together.radius_m)}
        onpointerdown={() => search.beginGesture()}
        onpointerup={() => search.endGesture()}
        oninput={(event) => search.setRadius(RADIUS_STEPS[Number(event.currentTarget.value)])}
        onchange={() => search.endGesture()}
        aria-label="How close they all stand"
        aria-valuetext={radiusText(search.together.radius_m)}
      />
      <span class="lm-pattern-metres mono">{radiusText(search.together.radius_m)}</span>
      {@render presets(search.together.radius_m, (metres) => search.setRadius(metres), 'How close they all stand, in words')}
    </div>

    {#if items.length >= 2}
      <div class="lm-pattern-pairs">
        <p class="lm-pattern-label">Nearer pairs <span class="lm-pattern-optional">optional</span></p>
        {#each search.together.pairs as pair, index (index)}
          <div class="lm-pattern-pair">
            <!-- a pair is two things: each side offers every thing but the other side's -->
            <select class="select" value={pair.a} onchange={(event) => search.setPair(index, { a: event.currentTarget.value })} aria-label="The first of pair {index + 1}">
              {#each items as item (item.id)}<option value={item.id} disabled={item.id === pair.b}>{numberOf(item.id)} · {nameOf(item)}</option>{/each}
            </select>
            <span>within</span>
            <input class="input mono" type="number" min="20" max="5000" step="10" value={pair.within_m} onchange={(event) => setWithin(index, event.currentTarget)} aria-label="Pair {index + 1} within metres" />
            <span>m of</span>
            <select class="select" value={pair.b} onchange={(event) => search.setPair(index, { b: event.currentTarget.value })} aria-label="The second of pair {index + 1}">
              {#each items as item (item.id)}<option value={item.id} disabled={item.id === pair.a}>{numberOf(item.id)} · {nameOf(item)}</option>{/each}
            </select>
            <button type="button" class="lm-pattern-x" onclick={() => search.setPair(index, null)} title="Let this pair go" aria-label="Let pair {index + 1} go"><Icon name="x" size={12} /></button>
            {@render presets(pair.within_m, (metres) => search.setPair(index, { within_m: metres }), `How close pair ${index + 1} stands, in words`)}
          </div>
        {/each}
        <button type="button" class="lm-pattern-add quiet" onclick={() => search.addPair()}><Icon name="plus" size={12} />A pair</button>
      </div>
    {/if}
  </div>

  {#if asking?.change}
    <ItemPicker {search} id={asking?.change} x={asking.x} y={asking.y} {width} {height} onclose={() => (asking = null)} />
  {:else if asking}
    <KindPicker
      bounded={false}
      x={asking.x}
      y={asking.y}
      {width}
      {height}
      heading="What stands there?"
      tags
      form={null}
      prepared={search.loadedId}
      onpick={(kind) => picked(kind)}
      onpicktag={(entry) => picked(kindForTag(entry, null, 'point'), namedOf(entry))}
      onscript={() => {
        asking = null;
        script();
      }}
      onclose={() => (asking = null)}
    />
  {/if}
</div>

<style>
  .lm-pattern {
    position: relative;
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-height: 0;
    background: var(--bg-1);
    color: var(--text-1);
    font-size: var(--fs-xs);
  }
  .lm-pattern-scroll {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 14px;
    min-height: 0;
    overflow-y: auto;
    padding: 14px 14px 18px;
  }
  .lm-pattern-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px 14px;
  }
  .lm-pattern-photo {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 28px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .lm-pattern-photo:hover {
    border-color: var(--border-strong);
  }
  .lm-pattern-say {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .lm-pattern-items {
    container-type: inline-size;
    display: grid;
    gap: 6px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lm-pattern-item {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 14px;
    padding: 6px 8px 6px 6px;
    border-radius: var(--r-lg);
    background: var(--bg-2);
    box-shadow: inset 3px 0 0 var(--kind);
  }
  .lm-pattern-item.on {
    background: color-mix(in srgb, var(--kind) 10%, var(--bg-2));
  }
  .lm-pattern-item.off {
    box-shadow: inset 3px 0 0 var(--border-strong);
    opacity: 0.55;
  }
  .lm-pattern-kind {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    max-width: 50%;
    height: 28px;
    padding: 0 9px 0 3px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: var(--bg-1);
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .lm-pattern-kind:hover {
    border-color: color-mix(in srgb, var(--kind) 60%, var(--border));
  }
  .lm-pattern-kind :global(svg[data-icon]) {
    color: var(--text-2);
  }
  .lm-pattern-name {
    overflow: hidden;
    color: var(--text-1);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-pattern-n {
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
  .lm-pattern-least {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--text-2);
  }
  .lm-pattern-least input {
    width: 52px;
    height: 26px;
    padding: 2px 6px;
    font-size: var(--fs-xs);
  }
  .lm-pattern-check {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    color: var(--text-1);
    cursor: pointer;
  }
  .lm-pattern-opts {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 14px;
  }
  .lm-pattern-item > .lm-pattern-x {
    margin-left: auto;
  }
  /* a narrow column: what is said of a thing goes under its name, the delete staying on the first line */
  @container (max-width: 520px) {
    .lm-pattern-opts {
      order: 3;
      flex-basis: 100%;
      padding-left: 30px;
    }
  }
  .lm-pattern-x {
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .lm-pattern-x:hover {
    color: var(--danger);
    background: var(--danger-soft);
  }
  .lm-pattern-add {
    display: inline-flex;
    align-items: center;
    align-self: flex-start;
    gap: 6px;
    height: 30px;
    padding: 0 12px;
    border: 1px dashed var(--border-strong);
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .lm-pattern-add:hover:not(:disabled) {
    border-color: var(--text-2);
    color: var(--text-1);
  }
  .lm-pattern-add:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .lm-pattern-adds {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .lm-pattern-add.quiet {
    height: 26px;
    border-style: solid;
    border-color: var(--border);
  }
  .lm-pattern-radius {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 12px;
  }
  .lm-pattern-presets {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .lm-pattern-pair .lm-pattern-presets {
    flex-basis: 100%;
  }
  .lm-pattern-preset {
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
  }
  .lm-pattern-preset .mono {
    color: var(--text-3);
  }
  .lm-pattern-preset:hover {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lm-pattern-preset.on {
    border-color: color-mix(in srgb, var(--accent) 55%, var(--border));
    color: var(--text-1);
  }
  .lm-pattern-more {
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .lm-pattern-more:hover {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lm-pattern-radius input {
    flex: 1;
    max-width: 320px;
    accent-color: var(--accent);
  }
  .lm-pattern-label {
    margin: 0;
    color: var(--text-2);
  }
  .lm-pattern-metres {
    min-width: 56px;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  .lm-pattern-optional {
    margin-left: 6px;
    color: var(--text-3);
  }
  .lm-pattern-pairs {
    display: grid;
    gap: 8px;
  }
  .lm-pattern-pair {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 8px;
    color: var(--text-2);
  }
  .lm-pattern-pair select {
    height: 26px;
    max-width: 160px;
    padding: 0 22px 0 8px;
    font-size: var(--fs-xs);
  }
  .lm-pattern-pair input {
    width: 64px;
    height: 26px;
    padding: 2px 6px;
    font-size: var(--fs-xs);
  }
</style>
