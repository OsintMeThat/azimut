<script>
  /**
   * The box that adds units, from any reading of the wall: a name and Enter files one and waits
   * for the next, a list pasted goes in whole, and a unit of the case that stands under another
   * command is moved, which asks since when in the same box. What is typed meanwhile stays in the
   * field.
   *
   *   <AddUnit {wall} by={id} anchor={button} onadded={(ids) => …} onclose={() => (adding = false)} />
   *
   * With an `anchor` it floats by that button. In the order of battle it is a panel of the room:
   * what is pressed on the wall meanwhile says where the next one goes (`where`, `by`).
   *
   * `where` 'under' `by` needs nothing more; 'beside' and 'over' need the `forest` they are drawn in.
   */
  import { onDestroy, tick, untrack } from 'svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import { addForce, addLoose, addUnit, moveOver, movesFrom, moveUnit } from '../../../lib/wall/orbatActs.js';
  import { addLines, heldLines } from '../../../lib/wall/orbatLines.js';
  import MakeBox from '../make/MakeBox.svelte';
  import MakePanel from '../make/MakePanel.svelte';
  import Target from '../make/Target.svelte';
  import MoveUnit from './MoveUnit.svelte';

  let {
    wall,
    forest = null,
    /** 'under' | 'beside' | 'over' | 'force', a force standing by nothing, | 'loose', under no command. */
    where = 'under',
    by = null,
    /** The button it floats by, or the box in the window its panel stands beside. */
    anchor = null,
    beside = null,
    side = null,
    /** The name in its field: what it opens with, and what is typed. */
    name = $bindable(''),
    exclude = [],
    /** The ids drawn already, and what shows one of them. */
    here = () => [],
    onshow = null,
    /** It opens on a list to paste: true, or its text. */
    list = false,
    /** Whether the wall has something to press, to say where a unit goes. */
    pressable = false,
    /** `(ids, { where, by })`: what was just added and by what, to bring in view. */
    onadded = () => {},
    /** Called when the unit is to go under nobody in particular. */
    onfree = null,
    onclose,
  } = $props();

  const HOW = { under: 'Under', over: 'Over', beside: 'Beside' };
  const nameOf = (id) => wall.nameOf(id) || forest?.nodes.get(id)?.label || wall.entity(id)?.label || 'that unit';
  const command = $derived(where === 'under' ? by : where === 'beside' ? forest?.nodes.get(by)?.parent ?? null : null);

  let box = $state();
  /** The force just made: what is typed next goes in it. */
  let started = $state(null);
  /** A unit of the case that stands elsewhere, waiting for its day: `{ unit, at, from, to, next, done }`. */
  let moving = $state.raw(null);
  let dirty = $state(false);
  /** A date typed and not used yet. */
  let dated = $state(false);

  /** A name goes where the box stood when it was entered, wherever the box stands by its turn. */
  const add = $derived.by(() => {
    const at = { where, by, force: null };
    return (unit) => put(unit, at);
  });
  /** A command over a unit comes one at a time: the box is done with it. */
  const only = (at) => (at.where === 'over' ? 'last' : true);
  async function put(unit, asked) {
    // names typed on while a force was on its way are its units
    const at = asked.force ? { where: 'under', by: asked.force } : asked;
    const mark = wall.mark();
    const taken = await movesFrom(wall, forest, unit, at);
    if (!mark()) throw new Error(`${unit.label} was not added: its wall was left first.`);
    if (taken) {
      const order = at.where === 'beside' ? forest.nodes.get(taken.parent).units.map((each) => each.id) : null;
      await box?.rests();
      return new Promise((done) => {
        moving = { unit, at, from: taken.from, to: taken.parent, ...(order ? { next: order[order.indexOf(at.by) + 1] ?? null } : {}), done };
      });
    }
    const id = at.where === 'force' ? await addForce(wall, unit, unit) : at.where === 'loose' ? await addLoose(wall, unit) : await addUnit(wall, forest, unit, at);
    if (at.where === 'force') asked.force = id;
    started = at.where === 'force' ? id : null;
    onadded([id], at);
    return only(at);
  }
  /** The question is answered, or given up: the next name takes its turn. */
  function answered(how) {
    const { done } = moving ?? {};
    moving = null;
    dated = false;
    done?.(how);
  }
  async function move(how) {
    const { unit: { id, label }, at, to, next } = moving;
    if (at.where === 'over') await moveOver(wall, forest, { id, label }, { by: at.by, to, ...how });
    else await moveUnit(wall, forest, id, { to, ...how, label, ...(next === undefined ? {} : { next }) });
    onadded([id], at);
    answered(only(at));
  }
  /** Its name is taken and it is another all the same: each battalion has its A Company. */
  async function another() {
    const { unit: { label, attrs }, at } = moving;
    onadded([await addUnit(wall, forest, { label, attrs }, at)], at);
    answered(only(at));
  }
  /** Shut by a press elsewhere or Escape: the question is given up, and the box goes once the rest is filed. */
  export function leave() {
    answered(false);
    box?.close();
  }
  $effect(() => {
    void where; void by;
    untrack(() => { if (!moving) box?.ready(); });
  });
  /** Over a unit there is one: a list has nowhere to go. */
  const lists = $derived(where === 'over' ? null : {
    held: (lines) => heldLines(wall, lines, { by: command }),
    add: async (lines, held, onstep) => {
      onadded(await addLines(wall, lines, held, { by: command, onstep }), { where, by });
      return only({ where });
    },
  });

  // what opened it has the keyboard again, unless something took it on the way
  const opener = untrack(() => anchor);
  onDestroy(() => void tick().then(() => { if (opener?.isConnected && document.activeElement === document.body) opener.focus({ preventScroll: true }); }));
</script>

{#snippet inside()}
  {#if moving}
    {#key moving}<MoveUnit {wall} unit={moving.unit.label} from={moving.from} to={nameOf(moving.to)} dated here={false} bind:dirty={dated} onmove={move} onanother={another} onclose={() => answered(false)} />{/key}
  {/if}
  <MakeBox bind:this={box} bind:name aside={Boolean(moving)} caseId={wall.state.caseId} kind={where === 'force' ? 'force' : 'unit'} title={where === 'force' ? 'New force' : 'New unit'} {exclude} {side} {here} {onshow} fresh={[wall.state.scene, wall.state.redos]} next={started && started === by ? 'Now its units.' : undefined}
    {lists} {list} bind:dirty onadd={add} {onclose}>
    {#if where in HOW}
      <Target how={HOW[where]} entity={wall.entity(by)} name={nameOf(by)} {side} onclear={onfree} />
      {#if pressable}<p class="tip">Click another one on the wall to change it.</p>{/if}
    {:else if where === 'loose' && pressable}
      <p class="tip lead">Under whom? <b>Click a force or a unit on the wall</b>, or leave it for later.</p>
    {/if}
  </MakeBox>
{/snippet}

{#if anchor}
  <FloatingMenu {anchor} width={344} role="dialog" label={moving ? 'Since when' : 'Add a unit'} column stays={dirty || dated} onclose={leave}>{@render inside()}</FloatingMenu>
{:else}
  <MakePanel {beside} label={moving ? 'Since when' : where === 'force' ? 'New force' : 'Add a unit'} onclose={leave}>{@render inside()}</MakePanel>
{/if}

<style>
  .tip { margin: -4px 0 0; color: var(--text-3); font-size: var(--fs-xs); line-height: 1.45; }
  .lead { margin: 0; padding: 8px 10px; border-inline-start: 2px solid var(--accent); background: var(--accent-soft); color: var(--text-1); }
</style>
