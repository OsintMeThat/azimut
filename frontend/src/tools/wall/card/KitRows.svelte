<script>
  /**
   * Seen and lost: a unit's equipment by model at the day read, one mark a vehicle while they
   * can be counted by eye. A model unfolds into the sightings its numbers come from.
   */
  import Icon from '../../../components/Icon.svelte';
  import { kitAt } from '../../../lib/wall/day.js';
  import { remove } from '../../../lib/wall/cardActs.js';
  import { conditionWord, countsOf, many, sourcesOf, startWords, whenText } from '../../../lib/wall/cardFacts.js';
  import { toast } from '../../../lib/state.svelte.js';
  import Face from '../Face.svelte';
  import KitEdit from './KitEdit.svelte';
  import KnowHow from './KnowHow.svelte';

  let { wall, unit } = $props();

  /** Past this many, marks stop being countable and a bar says the share. */
  const COUNTABLE = 24;
  const rows = $derived(kitAt(wall.facts, unit, wall.day));
  let open = $state(null);
  let sighting = $state(null);

  /** What was last counted, less what was lost since: a loss before that count is not in it. */
  const marks = (row) => {
    const { destroyed, abandoned, damaged } = row.since;
    return [
      ...Array(destroyed).fill('destroyed'), ...Array(abandoned).fill('abandoned'), ...Array(damaged).fill('damaged'),
      ...Array(Math.max(0, (row.seen ?? 0) - destroyed - abandoned - damaged)).fill('seen'),
    ];
  };
  const losses = (tally, after = '') => [['destroyed', tally.destroyed], ['abandoned', tally.abandoned], ['damaged', tally.damaged]].filter(([, count]) => count).map(([word, count]) => `${count} ${word}${after}`);
  /** "14 last seen 10 Jun 2026, 2 destroyed since, 6 lost before". */
  function totals(row) {
    if (row.seen === null) return losses(row).join(', ') || 'seen';
    const before = row.lost + row.damaged - row.since.lost - row.since.damaged;
    return [
      `${row.seen} last seen${row.seenOn === null ? '' : ` ${startWords(wall.facts, row.seenOn, row.statements)}`}`, ...losses(row.since, ' since'),
      before && `${before} ${row.damaged > row.since.damaged ? 'lost or damaged' : 'lost'} before`,
    ].filter(Boolean).join(', ');
  }
  const share = (row, count) => `${(100 * count) / Math.max(1, row.seen ?? 0, row.since.lost + row.since.damaged)}%`;
  const told = async (promise) => { try { await promise; } catch (e) { toast(e.message, 'danger'); } };

</script>

{#each rows as row (row.type)}
  {@const model = wall.entity(row.type)}
  {@const drawn = marks(row)}
  <div class="model" class:open={open === row.type}>
    <button type="button" class="press" aria-expanded={open === row.type} onclick={() => { open = open === row.type ? null : row.type; sighting = null; }}>
      <Face entity={model} size={30} />
      <span class="says">
        <span class="top"><b dir="auto">{model?.label ?? 'A model no longer in the case'}</b><small>{totals(row)}</small></span>
        {#if drawn.length > 1 && drawn.length <= COUNTABLE}
          <span class="marks" aria-hidden="true">{#each drawn as mark, i (i)}<i class={mark}></i>{/each}</span>
        {:else if drawn.length}
          <span class="bar" aria-hidden="true"><i class="destroyed" style:width={share(row, row.since.destroyed)}></i><i class="abandoned" style:width={share(row, row.since.abandoned)}></i><i class="damaged" style:width={share(row, row.since.damaged)}></i></span>
        {/if}
      </span>
      <span class="fold" class:open={open === row.type}><Icon name="chevronRight" size={13} /></span>
    </button>
    {#if open === row.type}
      <ul class="sightings">
        {#each countsOf(wall.facts, unit, row.type) as tie (tie.id)}
          {@const sources = sourcesOf(wall.facts, tie)}
          <li class:out={tie.confidence === -1}>
            <button type="button" class="one" aria-expanded={sighting === tie.id} onclick={() => (sighting = sighting === tie.id ? null : tie.id)}>
              <i class={conditionWord(tie.condition)}></i>
              <span>{tie.count ?? 'Some'} {conditionWord(tie.condition)}</span>
              <small>{whenText(tie.when, { on: true }) || 'no date'}</small>
              <small class:zero={!sources.length}>{sources.length ? many(sources.length, 'source') : 'no source'}</small>
            </button>
            {#if sighting === tie.id}
              <div class="edit">
                <KitEdit {wall} {tie} />
                <KnowHow {wall} {tie} />
                <button type="button" class="off" title="Undo brings it back" onclick={() => told(remove(wall, tie))}>Remove this sighting</button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
  </div>
{/each}

<style>
  .model.open { margin: 2px -6px 6px; padding: 0 6px; border-radius: var(--r-md); background: color-mix(in srgb, var(--bg-3) 45%, transparent); }
  .press { display: flex; align-items: center; gap: 8px; width: 100%; padding: 5px 0; text-align: start; cursor: pointer; }
  .says { display: grid; flex: 1; gap: 4px; min-width: 0; }
  .top { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 0 8px; font-size: var(--fs-sm); }
  .top b { max-width: 100%; overflow: hidden; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  .top small, .one small { color: var(--text-2); font-size: var(--fs-xs); }
  .one small { flex: none; }
  .marks { display: flex; flex-wrap: wrap; gap: 2px; }
  .marks i { width: 9px; height: 6px; border-radius: 1px; }
  i.seen { background: color-mix(in srgb, var(--text-2) 55%, transparent); }
  i.destroyed { background: var(--danger); }
  i.abandoned { background: color-mix(in srgb, var(--danger) 45%, transparent); box-shadow: inset 0 0 0 1px var(--danger); }
  i.damaged { background: var(--warn); }
  .bar { display: flex; overflow: hidden; height: 6px; border-radius: 2px; background: color-mix(in srgb, var(--text-2) 45%, transparent); }
  .fold { display: grid; flex: none; color: var(--text-3); transition: transform var(--motion-pop) var(--ease-out); }
  .fold.open { transform: rotate(90deg); }
  .sightings { display: grid; margin: 0; padding: 0 0 6px; list-style: none; }
  .sightings li { border-top: 1px solid var(--border); }
  .out .one span { text-decoration: line-through; }
  .one { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 30px; padding: 0; font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .one i { flex: none; width: 9px; height: 6px; border-radius: 1px; }
  .one span { flex: 1; min-width: 0; }
  .one small.zero { color: var(--text-3); }
  .one:hover span { text-decoration: underline; }
  .press:focus-visible, .one:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
  .edit { display: grid; gap: 10px; padding: 4px 0 10px; }
  .off { justify-self: start; padding: 0; color: var(--text-3); font-size: var(--fs-xs); cursor: pointer; }
  .off:hover { color: var(--danger); text-decoration: underline; }
</style>
