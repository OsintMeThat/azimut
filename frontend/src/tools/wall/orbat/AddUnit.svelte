<script>
  /**
   * The box that adds units by another, from any reading of the wall: a name and Enter files one
   * and waits for the next, a list pasted goes in whole, and a unit of the case that stands under
   * another command is moved, which asks since when in the same box.
   *
   *   <AddUnit {wall} by={id} anchor={button} onadded={(ids) => …} onclose={() => (adding = false)} />
   *
   * `where` 'under' `by` needs nothing more; 'beside' and 'over' need the `forest` they are drawn in.
   */
  import { onDestroy, tick, untrack } from 'svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import { addForce, addUnit, movesFrom, moveUnit } from '../../../lib/wall/orbatActs.js';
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
    /** `(ids)`: what was just added, to bring in view. */
    onadded = () => {},
    onclose,
  } = $props();

  const TITLES = { under: 'Under', over: 'Over', beside: 'Beside' };
  const nameOf = (id) => wall.nameOf(id) || forest?.nodes.get(id)?.label || wall.entity(id)?.label || 'that unit';
  const command = $derived(where === 'under' ? by : where === 'beside' ? forest?.nodes.get(by)?.parent ?? null : null);

  /** A unit of the case that stands elsewhere, waiting for its day: `{ id, label, from, next }`. */
  let moving = $state.raw(null);
  let dirty = $state(false);

  async function add(unit) {
    const taken = await movesFrom(wall, forest, unit, { where, by });
    if (taken) {
      dirty = false;
      const order = where === 'beside' ? forest.nodes.get(command).units.map((each) => each.id) : [];
      moving = { id: unit.id, label: unit.label, attrs: unit.attrs, from: taken.from, to: taken.parent, ...(where === 'beside' ? { next: order[order.indexOf(by) + 1] ?? null } : {}) };
      return;
    }
    const id = where === 'force' ? await addForce(wall, unit) : await addUnit(wall, forest, unit, { where, by });
    onadded([id]);
    if (where === 'over' || where === 'force') onclose();
  }
  async function move(how) {
    const { id, label, to, next } = moving;
    await moveUnit(wall, forest, id, { to, ...how, label, ...(next === undefined ? {} : { next }) });
    onadded([id]);
  }
  /** Its name is taken and it is another all the same: each battalion has its A Company. */
  async function another() {
    const { label, attrs } = moving;
    moving = null;
    onadded([await addUnit(wall, forest, { label, attrs }, { where, by })]);
  }
  /** Over a unit there is one: a list has nowhere to go. */
  const lists = $derived(where === 'over' ? null : {
    held: (lines) => heldLines(wall, lines, { by: command }),
    add: async (lines, held, onstep) => {
      onadded(await addLines(wall, lines, held, { by: command, onstep }));
      if (where === 'force') onclose();
    },
  });

  // what opened it has the keyboard again, unless something took it on the way
  const opener = untrack(() => anchor);
  onDestroy(() => void tick().then(() => { if (opener?.isConnected && document.activeElement === document.body) opener.focus({ preventScroll: true }); }));
</script>

<FloatingMenu {anchor} {at} width={340} role="dialog" label={moving ? 'Since when' : 'Add a unit'} column stays={dirty} {onclose}>
  {#if moving}
    <MoveUnit {wall} unit={moving.label} from={moving.from} to={nameOf(moving.to)} dated here={false} bind:dirty onmove={move} onanother={another} onclose={() => { dirty = false; moving = null; }} />
  {:else}
    <AddCard caseId={wall.state.caseId} title={where === 'force' ? 'Another force' : `${TITLES[where]} ${nameOf(by)}`} {exclude} {side} fresh={wall.state.scene}
      placeholder={where === 'force' ? 'An army, a company, a group…' : undefined} {lists} bind:dirty onadd={add} {onclose} />
  {/if}
</FloatingMenu>
