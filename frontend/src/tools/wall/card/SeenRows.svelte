<script>
  /**
   * Where a thing was seen, or who was seen at a place, the last first. A sighting opens as any
   * statement does; one read from a proof, which files nothing, opens the proof.
   */
  import Icon from '../../../components/Icon.svelte';
  import { openEntity } from '../../../lib/navigate.js';
  import { dateText, many, sourcesOf, tieOf } from '../../../lib/wall/cardFacts.js';
  import SureDots from './SureDots.svelte';

  let { wall, /** `sightRows`'s. */ rows, id } = $props();

  const FIRST = 6;
  let whole = $state(false);
  const day = (raw) => (raw ? dateText(raw, { once: true }).replace(/^(on|in) /, '') : 'No date');
  const sources = (row) => sourcesOf(wall.facts, tieOf(wall.facts, 'statement', row.id)).length;
</script>

<ul>
  {#each whole ? rows : rows.slice(0, FIRST) as row (row.key)}
    <li>
      <button type="button" title={row.proof ? `Read from “${row.proof.label}”, which opens` : 'See how it is known'} onclick={() => (row.proof ? openEntity(row.proof) : wall.pick('statement', row.id))}>
        <span class="says">
          <b dir="auto">{row.label ?? wall.nameOf(row.place === id ? row.who : row.place)}</b>
          <small>{day(row.when)}{#if row.disputed}<em>, disputed</em>{/if}</small>
        </span>
        {#if row.proof}<span class="count" aria-label="From a proof"><Icon name="proof" size={12} /></span>
        {:else}<SureDots value={row.confidence || null} /><span class="count" class:zero={!sources(row)} title={sources(row) ? many(sources(row), 'source') : 'No source'}>{sources(row)}<Icon name="paperclip" size={11} /></span>{/if}
      </button>
    </li>
  {/each}
</ul>
{#if !whole && rows.length > FIRST}<button type="button" class="more" onclick={() => (whole = true)}>{rows.length - FIRST} more</button>{/if}

<style>
  ul { display: grid; margin: 0; padding: 0; list-style: none; }
  li button { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 34px; padding: 3px 0; text-align: start; cursor: pointer; }
  .says { display: grid; flex: 1; min-width: 0; line-height: 1.3; }
  b { overflow: hidden; color: var(--text-1); font-size: var(--fs-sm); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  li button:hover b { text-decoration: underline; }
  small { color: var(--text-2); font-size: var(--fs-xs); }
  em { color: var(--warn); font-style: normal; }
  .count { display: inline-flex; align-items: center; gap: 2px; color: var(--text-2); font-size: var(--fs-xs); }
  .count.zero { color: var(--text-3); }
  .more { padding: 3px 0; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .more:hover { color: var(--text-1); text-decoration: underline; }
</style>
