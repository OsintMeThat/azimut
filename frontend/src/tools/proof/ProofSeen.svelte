<script>
  /**
   * Who or what is seen in the proof: people, units, vehicles and models of equipment.
   *
   * A person or a unit is a name and nothing else. A model or a vehicle also says whose it is,
   * how many and in what state, which the case dates by the proof and counts for the unit.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import { entityLabel } from '../../lib/entityTypes.svelte.js';
  import { asksOf, MODEL, SEEN_NEW, SEEN_STATES, SEEN_TYPES, seenWords, states } from '../../lib/proofSeen.js';
  import { toast, uiState } from '../../lib/state.svelte.js';
  import { formatTemporalValue } from '../../lib/timeline.js';
  import { lossWords } from '../../lib/wall/cardFacts.js';
  import AlreadyCounted from '../wall/card/AlreadyCounted.svelte';
  import Look from '../wall/card/Look.svelte';
  import PickOne from '../wall/card/PickOne.svelte';

  let {
    /** `ProofSeenList` */
    seen,
    rows,
    caseId,
    /** The proof's date, as written. */
    when = '',
    /** Opens a case when there is none yet. */
    ensure,
  } = $props();

  const cards = $derived(seen.cards);
  const named = $derived([...rows, ...seen.others].flatMap((row) => [row.entity, row.of, row.model]).filter(Boolean).join());
  $effect(() => {
    void [named, caseId];
    untrack(() => seen.readCards());
  });

  // whose, which model, in what state, on what day: any of them may make it a loss known already
  $effect(() => {
    void [rows, when, cards];
    untrack(() => seen.look());
  });
  const modelOf = (row) => cards[cards[row.entity]?.type === MODEL ? row.entity : row.model]?.label ?? 'it';

  function openDetails(thing) {
    uiState.openBoardEntity = thing.id;
    uiState.tool = 'board';
  }

  /** What is being picked: `{ key, field, anchor }`, the key null for a new row. */
  let picking = $state(null);
  let addButton = $state();
  const counted = $derived(rows.some((row) => states(row, cards[row.entity]?.type)));
  const moving = $derived(seen.moving);

  async function open(at) {
    try {
      await ensure();
      picking = at;
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  async function picked({ key, field }, what) {
    try {
      const done = key ? await seen.name(key, field, what) : await seen.add(what);
      if (done === null) toast(`${what.label} is already in the list.`, 'info', 1800);
      if (done === false && what) toast(`${what.label} is in the case, and not in this proof: another one was open.`, 'info', 4200);
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  /** An empty count is nobody's count; anything else has to be a whole number to be kept. */
  let wrong = $state({});
  function count(row, field) {
    const typed = field.value.trim();
    const value = typed === '' && !field.validity.badInput ? null : Number(typed);
    wrong = { ...wrong, [row.key]: value !== null && !(Number.isInteger(value) && value > 0 && value <= 1_000_000) };
    seen.miscount(row.key, wrong[row.key]);
    if (!wrong[row.key] && value !== row.count) seen.set(row.key, { count: value });
  }

  // the words of a count that is none go with the field, so nothing of them holds a save back
  onDestroy(() => { for (const key of Object.keys(wrong)) seen.miscount(key, false); });

  const asked = $derived(picking?.field ? asksOf(cards[rows.find((row) => row.key === picking.key)?.entity]?.type) : null);
</script>

<div class="meta-seen">
  {#if rows.length}
    <ul>
      {#each rows as row (row.key)}
        {@const thing = cards[row.entity]}
        {@const asks = asksOf(thing?.type)}
        <li class:thing={asks}>
          <div class="top">
            <Look entity={thing ?? { type: 'person', label: '' }} size={28} />
            <button type="button" class="name" title={`Open ${thing?.label ?? 'it'} in Details`} disabled={!thing} onclick={() => openDetails(thing)}>
              <bdi>{thing?.label ?? '…'}</bdi>
              {#if thing}<small>{entityLabel(thing.type)}</small>{/if}
            </button>
            <button type="button" class="off" aria-label={`Take ${thing?.label ?? 'it'} off the list`} title="Take off the list" onclick={() => seen.drop(row.key)}><Icon name="x" size={12} /></button>
          </div>
          {#if asks}
            <div class="says">
              {#if asks.count}
                <input
                  class="input" type="number" min="1" step="1" inputmode="numeric" placeholder="?" value={row.count}
                  aria-label={`How many ${thing.label}`} title="How many, empty when nobody counted" aria-invalid={wrong[row.key] || undefined}
                  onchange={(e) => count(row, e.currentTarget)}
                />
              {/if}
              <button type="button" class="pick" class:set={row.of} title={row.of ? 'Change whose it is' : 'Whose it is, if you know'} onclick={(e) => open({ key: row.key, field: 'of', anchor: e.currentTarget })}>
                {#if row.of}<span class="faint">of</span> <bdi>{cards[row.of]?.label ?? '…'}</bdi>{:else}Whose?{/if}<Icon name="chevronDown" size={11} />
              </button>
              {#if asks.model && (row.model || row.condition)}
                <button type="button" class="pick" class:set={row.model} title="Its model, which is what the unit's losses count" onclick={(e) => open({ key: row.key, field: 'model', anchor: e.currentTarget })}>
                  {#if row.model}<bdi>{cards[row.model]?.label ?? '…'}</bdi>{:else}Which model?{/if}<Icon name="chevronDown" size={11} />
                </button>
              {/if}
            </div>
            <div class="ways" role="group" aria-label={`In what state ${thing.label} is`}>
              {#each SEEN_STATES as state (state.id)}
                <button type="button" class:on={row.condition === state.id} class:lost={state.id} aria-pressed={row.condition === state.id} onclick={() => seen.set(row.key, { condition: state.id })}>{state.label}</button>
              {/each}
            </div>
            {#if row.same}
              <p class="said">Counted already: this proof becomes one more source of it. <button type="button" class="apart" onclick={() => seen.another(row.key)}>Count it apart</button></p>
            {:else if seen.maybe(row)}
              {@const loss = seen.maybe(row)}
              <AlreadyCounted words={lossWords(loss, modelOf(row))} from={loss.from} onsame={() => seen.sameAs(row.key, loss.id)} onother={() => seen.another(row.key)} />
            {/if}
            {#if wrong[row.key]}<p class="bad" role="alert">How many is a whole number, or nothing.</p>{/if}
          {/if}
        </li>
      {/each}
    </ul>
  {/if}

  <button type="button" class="btn btn-sm add" bind:this={addButton} onclick={() => open({ key: null, anchor: addButton })}>
    <Icon name="plus" size={13} />{rows.length ? 'Add another' : 'Add a person, a unit or equipment'}
  </button>

  {#if counted && !when.trim()}
    <p class="said">With no date on the proof, this counts from the start.</p>
  {/if}
  {#if moving}
    <p class="said moves" role="status">
      Saving moves {moving === 1 ? 'the statement' : `the ${moving} statements`} it files to {when.trim() ? formatTemporalValue(when.trim()).label : 'no date'}.
    </p>
  {/if}

  {#if seen.others.length}
    <div class="others">
      <h4>Stated elsewhere</h4>
      <ul>
        {#each seen.others as row (row.key)}
          {@const thing = cards[row.entity]}
          {#if thing}
            <li><button type="button" class="held" title="Open in Details, where it can be changed" onclick={() => openDetails(thing)}><Look entity={thing} size={22} /><span dir="auto">{seenWords(row, cards)}</span></button></li>
          {/if}
        {/each}
      </ul>
    </div>
  {/if}
</div>

{#if picking}
  {#key picking}
    {@const at = picking}
    <PickOne
      {caseId}
      anchor={at.anchor}
      types={at.field === 'of' ? asked?.owners ?? ['organization'] : at.field === 'model' ? [MODEL] : SEEN_TYPES}
      make={at.field === 'of' ? asked?.owners ?? [] : at.field === 'model' ? [MODEL] : SEEN_NEW}
      label={at.field === 'of' ? 'Whose it is' : at.field === 'model' ? 'Which model it is' : 'Who or what is seen'}
      placeholder="Search, or type a name…"
      also={at.field && rows.find((row) => row.key === at.key)?.[at.field] ? [{ label: at.field === 'of' ? 'Nobody known' : 'No known model', icon: 'x', run: () => picked(at, null) }] : []}
      onpick={(what) => picked(at, what)}
      onclose={() => (picking = null)}
    />
  {/key}
{/if}

<style>
  ul { display: grid; gap: 6px; margin: 0 0 7px; padding: 0; list-style: none; }
  li.thing { display: grid; gap: 7px; padding: 7px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-2); }
  .top { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .name { display: grid; flex: 1; min-width: 0; text-align: start; cursor: pointer; }
  .name bdi { overflow: hidden; color: var(--text-1); font-size: var(--fs-sm); text-overflow: ellipsis; white-space: nowrap; }
  .name:hover:not(:disabled) bdi { text-decoration: underline; text-underline-offset: 2px; }
  .name small { color: var(--text-3); font-size: var(--fs-xs); }
  .off { display: grid; place-items: center; flex: none; width: 22px; height: 22px; border-radius: var(--r-sm); color: var(--text-3); cursor: pointer; }
  .off:hover { background: var(--bg-3); color: var(--danger); }
  .says { display: flex; flex-wrap: wrap; gap: 5px; min-width: 0; }
  .says .input { width: 54px; padding: 3px 6px; }
  .pick { display: inline-flex; flex: 1 1 90px; align-items: center; gap: 4px; min-width: 0; padding: 3px 8px; border: 1px dashed var(--border-strong); border-radius: var(--r-sm); color: var(--text-2); font-size: var(--fs-sm); cursor: pointer; }
  .pick.set { border-style: solid; border-color: var(--border); background: var(--bg-1); color: var(--text-1); }
  .pick:hover { border-color: var(--accent); }
  .pick bdi { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pick :global(svg) { flex: none; margin-inline-start: auto; }
  .faint { color: var(--text-3); }
  .ways { display: grid; grid-template-columns: repeat(4, auto); overflow: hidden; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); }
  .ways button { padding: 4px 2px; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .ways button + button { border-inline-start: 1px solid var(--border); }
  .ways button:hover { background: var(--bg-3); }
  .ways button.on { background: var(--bg-3); box-shadow: inset 0 -2px 0 var(--accent); color: var(--text-1); font-weight: 600; }
  .ways button.on.lost { box-shadow: inset 0 -2px 0 var(--danger); }
  .add { width: 100%; justify-content: center; }
  .said { margin: 6px 0 0; color: var(--text-3); font-size: var(--fs-xs); line-height: 1.4; }
  .apart { padding: 0; color: var(--text-2); font-size: inherit; text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
  .apart:hover { color: var(--text-1); }
  li .said { margin: 0; }
  .moves { color: var(--text-2); }
  .bad { margin: 0; color: var(--danger); font-size: var(--fs-xs); }
  .others { margin-top: 10px; }
  .others h4 { margin: 0 0 4px; color: var(--text-3); font-size: var(--fs-xs); font-weight: 600; }
  .others ul { gap: 2px; margin: 0; }
  .held { display: flex; align-items: center; gap: 7px; width: 100%; min-width: 0; padding: 3px 5px; border-radius: var(--r-sm); color: var(--text-2); font-size: var(--fs-xs); text-align: start; cursor: pointer; }
  .held:hover { background: var(--bg-2); color: var(--text-1); }
  .held span:last-child { overflow: hidden; text-overflow: ellipsis; }
</style>
