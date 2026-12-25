<script>
  /**
   * A card of the People wall, drawn as what it is: a portrait, a unit's symbol, a crest and a
   * name, a plate, a point. Its box is given (`lib/wall/peopleCards.js`), so nothing is measured.
   */
  import Icon from '../../../components/Icon.svelte';
  import { entityIcon, mediaKindOf } from '../../../lib/entityIcon.js';
  import Face from '../Face.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';

  let { shape, entity, name, under = '', side = 'unknown', ended = false } = $props();

  const attrs = $derived(entity.attrs ?? {});
  /** The largest a portrait's name is written before its longest word would be cut in two. */
  const fit = $derived(Math.max(0.8, Math.min(1.5, 15.2 / Math.max(1, ...String(name ?? '').split(/[\s-]+/).map((word) => word.length)))));
  const plate = $derived(entity.type === 'vehicle' ? attrs.plate : entity.type === 'aircraft' ? attrs.registration : entity.type === 'vessel' ? attrs.imo && `IMO ${attrs.imo}` : null);
</script>

{#if shape === 'person'}
  <div class="person" class:bare={!entity.picture} style:--fit={fit}>
    <div class="portrait"><Face {entity} fill /></div>
    <div class="words"><b dir="auto">{name}</b>{#if under}<small dir="auto">{under}</small>{/if}</div>
  </div>
{:else if shape === 'unit'}
  <div class="flat unit" style:--of="var(--side-{side})">
    {#if entity.picture}<Face {entity} size={40} />{/if}
    <UnitSymbol {side} arm={attrs.arm ?? null} echelon={attrs.echelon ?? null} sure={entity.status !== 'suggested'} gone={ended} size={entity.picture ? 42 : 54} />
    <div class="words"><b dir="auto">{name}</b>{#if under}<small dir="auto">{under}</small>{/if}</div>
  </div>
{:else if shape === 'organization'}
  <div class="flat tiled">
    <div class="tile"><Face {entity} fill /></div>
    <div class="words"><b dir="auto">{name}</b>{#if under}<small dir="auto">{under}</small>{/if}</div>
  </div>
{:else if shape === 'account'}
  <div class="pill">
    <Face {entity} size={32} />
    <div class="words"><b dir="auto">{name}</b><small dir="auto">{under}</small></div>
  </div>
{:else if shape === 'chip'}
  <div class="pill thin"><Icon name={entityIcon(entity)} size={14} /><b class="mono" dir="auto">{name}</b></div>
{:else if shape === 'asset'}
  <div class="asset">
    <div class="ground">
      {#if entity.picture}<Face {entity} fill />{:else}<Icon name={entityIcon(entity)} size={46} />{/if}
    </div>
    <div class="caption">
      {#if plate}<span class="plate">{plate}</span>{/if}
      {#if name !== plate}<b dir="auto">{name}</b>{/if}
      <small dir="auto">{under}</small>
    </div>
  </div>
{:else if shape === 'place'}
  <div class="place">
    <div class="disc" class:lost={!entity.point}>
      {#if entity.picture}
        <Face {entity} fill />
      {:else}
        <svg viewBox="0 0 92 92" aria-hidden="true">
          <path d="M14 61c9-9 7-22 18-30s27-9 39 0M8 74c14-7 15-25 27-34s23-6 32 2 15 9 22 6M24 86c10-6 12-23 21-31s16-4 21 3 12 10 20 9M40 90c5-7 7-15 11-20s8-2 10 3 6 9 12 11" />
          {#if entity.point}<path class="aim" d="M46 28v11M46 53v11M28 46h11M53 46h11" /><circle class="aim" cx="46" cy="46" r="3.4" />{:else}<text x="46" y="55">?</text>{/if}
        </svg>
      {/if}
    </div>
    <b dir="auto">{name}</b>
    {#if name !== under}<small class:mono={/^-?\d+\.\d{4},/.test(under)} dir="auto">{under}</small>{/if}
  </div>
{:else if shape === 'picture'}
  <div class="picture">
    <Face {entity} fill />
    {#if mediaKindOf(entity) === 'video'}<span class="play"><Icon name="play" size={15} /></span>{/if}
    <div class="words"><b dir="auto">{name}</b></div>
  </div>
{:else}
  <div class="flat doc">
    <span class="glyph"><Icon name={entityIcon(entity)} size={18} /></span>
    <div class="words"><b dir="auto">{name}</b><small>{under}</small></div>
  </div>
{/if}

<style>
  div {
    min-width: 0;
  }
  /* seen from further off, a name is written larger (`--fine`, set by the wall in a few steps) */
  div {
    --far: min(var(--fine, 1), 1.5);
    --far-flat: min(var(--fine, 1), 1.3);
  }
  b {
    font-size: calc(12.5px * var(--far));
    font-weight: 650;
    line-height: 1.22;
  }
  small {
    overflow: hidden;
    color: var(--text-2);
    font-size: calc(10.5px * min(var(--fine, 1), 1.2));
    line-height: 1.3;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .words {
    display: grid;
    gap: 1px;
  }
  .words b {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow-wrap: anywhere;
  }
  .person,
  .flat,
  .asset,
  .picture {
    width: 100%;
    height: 100%;
    overflow: hidden;
    border-radius: inherit;
    background: var(--bg-2);
  }

  .person {
    position: relative;
  }
  .portrait {
    position: absolute;
    inset: 0;
  }
  .person .words {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    padding: 30px 9px 8px;
    background: linear-gradient(transparent, rgba(8, 9, 12, 0.72) 46%, rgba(8, 9, 12, 0.88));
    color: #fff;
  }
  .person .words small {
    color: rgba(255, 255, 255, 0.78);
  }
  .person b {
    font-size: calc(12.5px * min(var(--far), var(--fit)));
  }
  .bare .portrait {
    bottom: 34%;
  }
  .bare .words {
    padding-top: 9px;
    background: var(--bg-2);
    color: var(--text-1);
    align-content: center;
    min-height: 34%;
  }
  .bare .words small {
    color: var(--text-2);
  }

  .flat b {
    font-size: calc(12.5px * var(--far-flat));
  }
  .flat {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 0 11px;
  }
  .unit {
    border-left: 3px solid var(--of);
    padding-left: 9px;
  }
  .tiled {
    padding-left: 0;
  }
  .tile {
    flex: none;
    width: 58px;
    height: 100%;
  }
  .glyph {
    display: grid;
    flex: none;
    place-items: center;
    width: 34px;
    height: 34px;
    border-radius: var(--r-sm);
    background: color-mix(in srgb, var(--family) 18%, transparent);
    color: var(--family);
  }

  .pill {
    display: flex;
    align-items: center;
    gap: 9px;
    width: 100%;
    height: 100%;
    padding: 0 16px 0 7px;
    overflow: hidden;
    border-radius: 99px;
    background: var(--bg-2);
  }
  .pill .words b,
  .thin b {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .thin {
    gap: 8px;
    padding-left: 13px;
  }
  .thin :global(svg) {
    flex: none;
    color: var(--family);
  }
  .thin b {
    font-size: calc(12px * var(--far-flat));
    font-weight: 500;
  }

  .asset {
    display: flex;
    flex-direction: column;
  }
  .ground {
    display: grid;
    flex: 1;
    place-items: center;
    min-height: 0;
    overflow: hidden;
    background:
      linear-gradient(color-mix(in srgb, var(--text-1) 6%, transparent) 1px, transparent 1px) 0 -1px / 14px 14px,
      linear-gradient(90deg, color-mix(in srgb, var(--text-1) 6%, transparent) 1px, transparent 1px) -1px 0 / 14px 14px,
      color-mix(in srgb, var(--family) 7%, var(--bg-1));
    color: var(--family);
  }
  .caption {
    display: flex;
    flex: none;
    align-items: center;
    gap: 7px;
    height: 32px;
    padding: 0 9px;
  }
  .caption b {
    flex: 0 1 auto;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .caption small {
    flex: 1 1 0;
    text-align: right;
  }
  .plate {
    flex: none;
    padding: 1px 6px;
    border: 1px solid rgba(0, 0, 0, 0.45);
    border-left: 4px solid #3c69b4;
    border-radius: 3px;
    background: #f1efe6;
    color: #17181b;
    font: 700 calc(11.5px * var(--far-flat)) var(--font-mono);
    letter-spacing: 0.03em;
    white-space: nowrap;
  }

  .place {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
  }
  .place b,
  .place small {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    /* its name stands on the ground itself, over the lines passing there */
    text-shadow: 0 0 3px var(--bg-0), 0 0 6px var(--bg-0);
  }
  .place b {
    margin-top: 7px;
  }
  .place small.mono {
    font-size: calc(10px * min(var(--fine, 1), 1.2));
  }
  .disc {
    flex: none;
    width: 92px;
    height: 92px;
    overflow: hidden;
    border: 2px solid var(--family);
    border-radius: 50%;
    background: color-mix(in srgb, var(--family) 13%, var(--bg-1));
    box-shadow: var(--shadow-1);
  }
  .disc.lost {
    border-style: dashed;
  }
  .disc path {
    fill: none;
    stroke: color-mix(in srgb, var(--family) 42%, transparent);
    stroke-width: 1.1;
  }
  .disc .aim {
    fill: none;
    stroke: var(--text-1);
    stroke-width: 1.7;
  }
  .disc text {
    fill: var(--family);
    font-size: 26px;
    font-weight: 600;
    text-anchor: middle;
  }

  .picture {
    position: relative;
  }
  .picture .words {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    padding: 22px 10px 7px;
    background: linear-gradient(transparent, rgba(8, 9, 12, 0.8));
    color: #fff;
  }
  .picture .words b {
    display: block;
    overflow: hidden;
    font-size: calc(11.5px * var(--far));
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .play {
    position: absolute;
    top: 50%;
    left: 50%;
    display: grid;
    place-items: center;
    width: 34px;
    height: 34px;
    transform: translate(-50%, -58%);
    border-radius: 50%;
    background: rgba(8, 9, 12, 0.62);
    color: #fff;
  }
</style>
