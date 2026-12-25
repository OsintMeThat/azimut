<script>
  /**
   * What the wall does not know, behind one button: each line opens the card it is about.
   *
   * The button counts only what somebody has to settle, two answers or two sightings too far
   * apart. What nobody knows yet is in the list, folded by kind, and never counted on it: a wall
   * full of that may be a good one. `lib/wall/gaps.js` finds them at the day the wall rests on:
   * they wait while a hand is moving through the days.
   */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { dayOf, today } from '../../../lib/wall/day.js';
  import { shownIn } from '../../../lib/wall/days.js';
  import { GAP_KINDS, gapsOf } from '../../../lib/wall/gaps.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';

  let { wall, canvas = null } = $props();

  const whole = $derived(!wall.state.scene.truncated);
  /** A gap is about a card of the reading on screen, the only ones it can go to. */
  const shown = $derived(new Set([...shownIn(wall.facts, wall.state.spec)].filter((id) => wall.entity(id))));
  const gaps = $derived(gapsOf(wall.known, dayOf(wall.state.spec.day) ?? today(), { told: wall.state.spec.show.apart ?? [], on: (id) => shown.has(id), whole }));
  const groups = $derived(GAP_KINDS.map((group) => ({ ...group, gaps: gaps.filter((gap) => gap.kind === group.kind) })).filter((group) => group.gaps.length));
  const settle = $derived(groups.filter((group) => group.settle).reduce((sum, group) => sum + group.gaps.length, 0));

  let button = $state();
  let open = $state(false);
  /** The headings unfolded, by kind. */
  let opened = $state([]);

  function toggle() {
    open = !open;
    // one heading alone has nothing to be folded for
    opened = groups.length === 1 ? [groups[0].kind] : [];
  }
  const fold = (kind) => (opened = opened.includes(kind) ? opened.filter((one) => one !== kind) : [...opened, kind]);
  function show({ pick, at }) {
    open = false;
    wall.pick(pick.kind, pick.id);
    canvas?.reveal?.(at);
  }
</script>

{#snippet lines(group)}
  {#each group.gaps as gap (gap.key)}
    <button type="button" class="gap" onclick={() => show(gap)}><span dir="auto">{gap.text}</span><Icon name="chevronRight" size={12} /></button>
  {/each}
{/snippet}

<button type="button" class="btn btn-sm gaps" class:on={open} bind:this={button} aria-haspopup="dialog" aria-expanded={open}
  title="What disagrees, what has no source and what nobody knows, at this day" onclick={toggle}>
  <Icon name={settle ? 'alert' : 'help'} size={13} />{settle ? `${settle} to settle` : 'To check'}
</button>

{#if open}
  <FloatingMenu anchor={button} width={330} align="end" below role="dialog" label="To check" onclose={() => (open = false)}>
    <div use:holdsKeys>
      {#each groups as group (group.kind)}
        {@const all = group.settle || opened.includes(group.kind)}
        <section aria-label={group.label}>
          {#if group.settle}<h3>{group.label}<span>{group.gaps.length}</span></h3>
          {:else}<h3><button type="button" class="kind" aria-expanded={all} onclick={() => fold(group.kind)}>{group.label}<span>{group.gaps.length}</span><i class:open={all}><Icon name="chevronRight" size={12} /></i></button></h3>{/if}
          {#if all}{@render lines(group)}{/if}
        </section>
      {:else}
        {#if !shown.size}<p class="fm-note">Nothing on this reading yet.</p>
        {:else if whole}<p class="fm-note">Everything here has a source, and every unit a leader and a base.</p>{/if}
      {/each}
      {#if !whole}<p class="fm-note">Not everything is read here: a wall reads 3,000 things at most. Who leads a unit or where it is based may be missing.</p>{/if}
    </div>
  </FloatingMenu>
{/if}

<style>
  .gaps { white-space: nowrap; }
  .gaps.on { background: var(--bg-3); }
  section + section { border-top: 1px solid var(--border); }
  h3 { display: flex; gap: 6px; margin: 0; padding: 8px 8px 4px; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  h3:has(.kind) { padding: 0; }
  h3 span { color: var(--text-3); font-weight: 400; }
  .kind { display: flex; flex: 1; align-items: center; gap: 6px; padding: 8px; border-radius: var(--r-sm); font: inherit; cursor: pointer; }
  .kind:hover, .kind:focus-visible { background: var(--bg-3); color: var(--text-1); }
  .kind i { display: grid; margin-inline-start: auto; color: var(--text-3); transition: transform var(--motion-pop) var(--ease-out); }
  .kind i.open { transform: rotate(90deg); }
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
</style>
