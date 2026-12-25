<script>
  /**
   * What the wall does not know, behind one button: each line opens the card it is about.
   *
   * The button says how many, in words and never as a warning light: a wall full of them may
   * be a good one. `lib/wall/gaps.js` finds them at the day the wall rests on: they wait while
   * a hand is moving through the days.
   */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { many } from '../../../lib/wall/cardFacts.js';
  import { dayOf, today } from '../../../lib/wall/day.js';
  import { GAP_KINDS, gapsOf } from '../../../lib/wall/gaps.js';

  let { wall, canvas = null } = $props();

  /** How many of a kind are listed before the rest is asked for. */
  const FIRST = 8;
  const whole = $derived(!wall.state.scene.truncated);
  const gaps = $derived(gapsOf(wall.known, dayOf(wall.state.spec.day) ?? today(), { told: wall.state.spec.show.apart ?? [], on: (id) => Boolean(wall.entity(id)), whole }));
  const groups = $derived(GAP_KINDS.map((group) => ({ ...group, gaps: gaps.filter((gap) => gap.kind === group.kind) })).filter((group) => group.gaps.length));

  let button = $state();
  let open = $state(false);
  /** The headings opened past their first lines. */
  let opened = $state([]);

  function toggle() {
    open = !open;
    opened = [];
  }
  function show(gap) {
    open = false;
    wall.pick(gap.pick.kind, gap.pick.id);
    canvas?.reveal?.(gap.at);
  }
</script>

<button type="button" class="btn btn-sm gaps" class:on={open} bind:this={button} aria-haspopup="dialog" aria-expanded={open}
  title="What disagrees, what has no source and what nobody knows, at this day" onclick={toggle}>
  <Icon name="alert" size={13} />{gaps.length ? many(gaps.length, 'gap') : 'No gaps'}
</button>

{#if open}
  <FloatingMenu anchor={button} width={330} align="end" role="dialog" label="Gaps" onclose={() => (open = false)}>
    {#each groups as group (group.kind)}
      {@const all = opened.includes(group.kind)}
      <section aria-label={group.label}>
        <h3>{group.label}<span>{group.gaps.length}</span></h3>
        {#each all ? group.gaps : group.gaps.slice(0, FIRST) as gap (gap.key)}
          <button type="button" class="gap" onclick={() => show(gap)}><span dir="auto">{gap.text}</span><Icon name="chevronRight" size={12} /></button>
        {/each}
        {#if !all && group.gaps.length > FIRST}
          <button type="button" class="more" onclick={() => (opened = [...opened, group.kind])}>{group.gaps.length - FIRST} more</button>
        {/if}
      </section>
    {:else}
      {#if whole}<p class="fm-note">Everything on this wall has a source, and every unit a leader and a base.</p>{/if}
    {/each}
    {#if !whole}<p class="fm-note">Not everything is read here: a wall reads 3,000 things at most. Who leads a unit or where it is based may be missing.</p>{/if}
  </FloatingMenu>
{/if}

<style>
  .gaps { white-space: nowrap; }
  .gaps.on { background: var(--bg-3); }
  section + section { margin-top: 6px; border-top: 1px solid var(--border); }
  h3 {
    display: flex;
    gap: 6px;
    margin: 0;
    padding: 8px 8px 4px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  h3 span { color: var(--text-3); font-weight: 400; }
  .gap {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 6px 8px;
    border-radius: var(--r-sm);
    color: var(--text-1);
    font-size: var(--fs-sm);
    line-height: 1.35;
    text-align: start;
    cursor: pointer;
  }
  .gap span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .gap :global(svg) { flex: none; color: var(--text-3); }
  .gap:hover, .gap:focus-visible { background: var(--bg-3); }
  .more { padding: 4px 8px 6px; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .more:hover { color: var(--text-1); text-decoration: underline; }
</style>
