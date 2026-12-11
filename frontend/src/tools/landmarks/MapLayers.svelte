<script>
  /**
   * What the area's map data may hold, as layers on the map: every kind, whatever the photo shows, each
   * switched on or off by a press on its row, the roads seen from space with them, and one press for all.
   * A kind the data loaded lacks says so and comes with the next load; a kind too many to draw at once is
   * drawn where the map looks, its row saying how many are in view.
   */
  import Icon from '../../components/Icon.svelte';
  import { GROUND_KINDS } from '../../lib/landmarks/clues.js';
  import { featuresName } from '../../lib/landmarks/features.js';
  import { kindColour } from '../../lib/landmarks/laid.js';
  import { SEEN_COLOUR } from '../../lib/landmarks/seen.js';

  /** The Landmarks store (`state.svelte.js`). */
  let { search } = $props();

  const KINDS = GROUND_KINDS.map((one) => one.id);
  const shown = $derived(new Set(search.layerKinds));
  /** The roads seen from space follow their default, on, until switched. */
  const seenShown = $derived(search.seenOn ?? true);
  const allOn = $derived(KINDS.every((kind) => shown.has(kind)) && seenShown);

  const count = (n) => n.toLocaleString('en-US');

  /** What a row says beside its name: how many, how many in view, or why none yet. */
  function countOf(kind) {
    const data = search.featureLayers.find((one) => one.key === `kind:${kind}`)?.data;
    if (!data || data.status === 'waiting') return '';
    if (data.status === 'lacking') return 'not loaded';
    if (data.status === 'reading') return '…';
    if (data.status === 'failed') return 'not read';
    const shown = data.features?.length ?? 0;
    if (data.inView !== null && data.inView !== undefined) return data.truncated ? `${count(shown)} of ${count(data.inView)} in view` : `${count(data.inView)} in view`;
    return data.truncated ? `${count(shown)} of ${count(data.total)}` : count(data.total);
  }

  /** Whether a row's kind is drawn cut short: too many where the map looks. */
  const cutOf = (kind) => Boolean(search.featureLayers.find((one) => one.key === `kind:${kind}`)?.data?.truncated);

  /** What a row's hover says: what a press does, and what waits for it. */
  function titleOf(kind) {
    if (shown.has(kind)) return 'Shown on the map: press to hide';
    if (search.ready && !search.loadedKinds.includes(kind)) return 'Show them on the map: not loaded yet, they come with the next load';
    return 'Show every one the map data holds here, whatever the photo shows';
  }
</script>

<div class="lm-layers" role="group" aria-label="Map layers">
  <div class="lm-layers-head">
    <span>On the map</span>
    <button
      type="button"
      class="lm-layers-all"
      class:on={allOn}
      aria-pressed={allOn}
      title={allOn ? 'Hide every layer' : 'Show everything the map data holds'}
      onclick={() => search.showAllLayers(!allOn)}><Icon name={allOn ? 'eye' : 'eyeOff'} size={12} />All</button
    >
  </div>
  <ul>
    {#each KINDS as kind (kind)}
      <li>
        <button
          type="button"
          class="lm-layer"
          class:on={shown.has(kind)}
          aria-pressed={shown.has(kind)}
          style:--kind={kindColour(kind)}
          title={titleOf(kind)}
          onclick={() => search.toggleLayer(kind)}
        >
          <Icon name={shown.has(kind) ? 'eye' : 'eyeOff'} size={13} />
          <i class="lm-swatch" aria-hidden="true"></i>
          <span class="lm-layer-name">{featuresName({ kind })}</span>
          {#if shown.has(kind)}<span class="lm-layer-count" title={cutOf(kind) ? 'Too many to draw at once: zoom in to see them all' : null}>{countOf(kind)}</span>{/if}
        </button>
      </li>
    {/each}
    <li>
      <button
        type="button"
        class="lm-layer"
        class:on={seenShown}
        aria-pressed={seenShown}
        style:--kind={SEEN_COLOUR}
        title="Roads Meta and Microsoft detected from imagery that OpenStreetMap lacks, dashed"
        onclick={() => search.setSeen(!seenShown)}
      >
        <Icon name={seenShown ? 'eye' : 'eyeOff'} size={13} />
        <i class="lm-swatch dashed" aria-hidden="true"></i>
        <span class="lm-layer-name">Roads seen from space</span>
      </button>
    </li>
  </ul>
</div>

<style>
  .lm-layers {
    margin-top: 12px;
  }
  .lm-layers-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 2px;
    color: var(--text-3);
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  .lm-layers-all {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 22px;
    padding: 0 7px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font-size: 11px;
    font-weight: 500;
    letter-spacing: 0;
    text-transform: none;
    cursor: pointer;
  }
  .lm-layers-all:hover {
    color: var(--text-1);
  }
  .lm-layers-all.on {
    border-color: var(--accent);
    color: var(--accent);
  }
  ul {
    display: grid;
    gap: 1px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lm-layer {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    height: 26px;
    padding: 0 6px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-3);
    font-size: 12px;
    text-align: left;
    cursor: pointer;
    transition:
      color var(--motion-hover) var(--ease),
      background var(--motion-hover) var(--ease);
  }
  .lm-layer:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-layer.on {
    color: var(--text-1);
  }
  .lm-layer:focus-visible,
  .lm-layers-all:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
  }
  .lm-swatch {
    flex: none;
    width: 10px;
    height: 10px;
    border-radius: 2px;
    background: var(--kind);
    opacity: 0.35;
  }
  .lm-layer.on .lm-swatch {
    opacity: 1;
  }
  .lm-swatch.dashed {
    height: 0;
    border-top: 2px dashed var(--kind);
    border-radius: 0;
    background: none;
  }
  .lm-layer-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-layer-count {
    flex: none;
    color: var(--text-3);
    font-size: 11px;
    font-variant-numeric: tabular-nums;
  }
</style>
