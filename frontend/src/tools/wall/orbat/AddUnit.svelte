<script>
  /**
   * The box that adds units by another, from any reading of the wall: a name and Enter files one
   * and waits for the next, a list pasted goes in whole, and a unit of the case that stands under
   * another command is moved, which asks since when in the same box. What is typed meanwhile stays
   * in the field.
   *
   *   <AddUnit {wall} by={id} anchor={button} onadded={(ids) => …} onclose={() => (adding = false)} />
   *
   * `where` 'under' `by` needs nothing more; 'beside' and 'over' need the `forest` they are drawn in.
   */
  import { onDestroy, tick, untrack } from 'svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import { addForce, addUnit, moveOver, movesFrom, moveUnit } from '../../../lib/wall/orbatActs.js';
  import { addLines, heldLines } from '../../../lib/wall/orbatLines.js';
  import AddCard from './AddCard.svelte';
  import MoveUnit from './MoveUnit.svelte';

  let {
    wall,
    forest = null,
    /** 'under' | 'beside' | 'over' | 'force', a force standing by nothing. */
    where = 'under',
    by = null,
    /** The button it floats by, or a point of the window. */
    anchor = null,
    at = null,
    side = null,
    exclude = [],
    /** `(ids, { where, by })`: what was just added and by what, to bring in view. */
    onadded = () => {},
    onclose,
  } = $props();

  const TITLES = { under: 'Under', over: 'Over', beside: 'Beside' };
  const nameOf = (id) => wall.nameOf(id) || forest?.nodes.get(id)?.label || wall.entity(id)?.label || 'that unit';
  const command = $derived(where === 'under' ? by : where === 'beside' ? forest?.nodes.get(by)?.parent ?? null : null);

  let box = $state();
  /** A unit of the case that stands elsewhere, waiting for its day: `{ unit, at, from, to, next, done }`. */
  let moving = $state.raw(null);
  let dirty = $state(false);
  /** A date typed and not used yet. */
  let dated = $state(false);

  /** A name goes where the box stood when it was entered, wherever the box stands by its turn. */
  const add = $derived.by(() => {
    const at = { where, by };
    return (unit) => put(unit, at);
  });
  /** A command over a unit, or a force, comes one at a time: the box is done with it. */
  const only = (at) => (at.where === 'over' || at.where === 'force' ? 'last' : true);
  async function put(unit, at) {
    const here = wall.mark();
    const taken = await movesFrom(wall, forest, unit, at);
    if (!here()) throw new Error(`${unit.label} was not added: its wall was left first.`);
    if (taken) {
      const order = at.where === 'beside' ? forest.nodes.get(taken.parent).units.map((each) => each.id) : null;
      await box?.rests();
      return new Promise((done) => {
        moving = { unit, at, from: taken.from, to: taken.parent, ...(order ? { next: order[order.indexOf(at.by) + 1] ?? null } : {}), done };
      });
    }
    onadded([at.where === 'force' ? await addForce(wall, unit) : await addUnit(wall, forest, unit, at)], at);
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
  function leave() {
    answered(false);
    box?.close();
  }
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

<FloatingMenu {anchor} {at} width={340} role="dialog" label={moving ? 'Since when' : 'Add a unit'} column stays={dirty || dated} onclose={leave}>
  {#if moving}
    {#key moving}<MoveUnit {wall} unit={moving.unit.label} from={moving.from} to={nameOf(moving.to)} dated here={false} bind:dirty={dated} onmove={move} onanother={another} onclose={() => answered(false)} />{/key}
  {/if}
  <AddCard bind:this={box} aside={Boolean(moving)} caseId={wall.state.caseId} title={where === 'force' ? 'Another force' : `${TITLES[where]} ${nameOf(by)}`} {exclude} {side} fresh={wall.state.scene}
    placeholder={where === 'force' ? 'An army, a company, a group…' : undefined} {lists} bind:dirty onadd={add} {onclose} />
</FloatingMenu>
