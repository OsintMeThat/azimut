<script>
  /**
   * The order of battle: each force in its zone, its units under their commands, at the day the
   * wall is read.
   *
   * Nothing here is drawn by hand. The case says who stands under whom and when, this wall says
   * which forces to show, on whose side, in what order and what is folded, and
   * `lib/wall/orbat*.js` lays it out. A unit dropped on another command asks since when, and the
   * answer is a dated statement of the case. What a turn of the days moves is seen moving.
   */
  import { tick, untrack } from 'svelte';
  import ContextMenu from '../../components/ContextMenu.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import Icon from '../../components/Icon.svelte';
  import { toast } from '../../lib/state.svelte.js';
  import { CLICK_SLOP } from '../../lib/wall/camera.svelte.js';
  import { dayText, many } from '../../lib/wall/cardFacts.js';
  import { heldAt, today, turnsOf } from '../../lib/wall/day.js';
  import { drawOrbat, planOrbat, readDays } from '../../lib/wall/orbat.js';
  import {
    addForce, addLoose, dropProposal, hide, keepProposal, moveUnit, raise, reorder, setFold, setFolds, setSide, shiftForce, showHidden,
  } from '../../lib/wall/orbatActs.js';
  import { addLines, heldLines } from '../../lib/wall/orbatLines.js';
  import { cardOf, disputes, proposalsOf, sideOf, strengthWords, sumOf } from '../../lib/wall/orbatCards.js';
  import { dropAt } from '../../lib/wall/orbatDrop.js';
  import { above, foldOrder, roomOf } from '../../lib/wall/orbatFold.js';
  import { CARD, LOOSE, pathOf } from '../../lib/wall/orbatLayout.js';
  import { below, readLives, readOut, readTree } from '../../lib/wall/orbatTree.js';
  import { forcesShown } from '../../lib/wall/seeds.js';
  import { steady } from '../../lib/wall/steady.js';
  import ChangeForm from './card/ChangeForm.svelte';
  import PickOne from './card/PickOne.svelte';
  import AddCard from './orbat/AddCard.svelte';
  import AddUnit from './orbat/AddUnit.svelte';
  import DeleteOne from './orbat/DeleteOne.svelte';
  import MoveUnit from './orbat/MoveUnit.svelte';
  import StartTree from './orbat/StartTree.svelte';
  import TreeCanvas from './orbat/TreeCanvas.svelte';
  import UnitCard from './orbat/UnitCard.svelte';
  import ZoneHead from './orbat/ZoneHead.svelte';

  let { wall, oncanvas = () => {} } = $props();

  let sheet = $state.raw(null);
  const say = (error) => toast(error.message, 'danger');

  // -- what is drawn -------------------------------------------------------------------------

  const facts = $derived(wall.facts);
  const tree = $derived(readTree(facts));
  const lives = $derived(readLives(facts));
  const waiting = $derived(proposalsOf(facts));
  /** The forces it draws: those the wall was given, else those its cards make. */
  const spec = $derived.by(() => {
    const { orbat, people } = wall.state.spec;
    return { orbat: $state.snapshot(forcesShown(facts, { orbat, people })) };
  });

  /** How much the cards say: 'less', 'usual' or 'all', set for the three readings in the bar. */
  const level = $derived(wall.state.spec.show.level ?? 'usual');
  const show = $derived({ lead: level !== 'less', kit: level !== 'less', crest: level !== 'less' });
  /** The units with a line for their base: those that ever had one, so a card keeps its height through the days. */
  const sites = $derived(level === 'all' ? new Set([...facts.said.keys(), ...facts.base.keys()].filter((key) => key.startsWith('based-at ')).map((key) => key.slice(9))) : null);

  /** What a search, a gap or a hand opened for a look, and what the last turn of the days did. */
  let opened = $state.raw(new Set());
  let turned = $state.raw(new Set());

  const room = $derived(roomOf(sheet?.camera));
  const days = $derived(readDays(tree, spec, today()));
  const plan = $derived(planOrbat({ tree, days, lives, spec, opened: new Set([...opened, ...turned]), room, sites }));
  const drawing = $derived(drawOrbat({ tree, spec, plan, day: wall.day, sites }));
  const forest = $derived(drawing.forest);
  // a day touches a few units: what says the same as the day before is the same object, and is not drawn again
  const [sameAll, sameInfo, sameBox, sameLine, sameTie] = [steady(), steady(), steady(), steady(), steady()];
  const all = $derived(sameAll(readOut(tree, lives, forest, wall.day)));
  const infos = $derived(sameInfo([...forest.nodes.keys()].map((id) => [id, infoOf(id)])));
  const ties = $derived(sameTie([...forest.nodes.keys()].map((id) => [id, heldAt(facts, 'part-of', id, wall.day)])));
  const bare = $derived(!spec.orbat.roots.length && !spec.orbat.loose.length);
  const kept = $derived(sameBox([...drawing.zones.map((zone) => ({ ...zone, id: `zone ${zone.id}`, of: zone.id, zone: true })), ...drawing.cards.values()].map((box) => [box.id, box])));
  const boxes = $derived([...kept.values()]);
  const ways = $derived(sameLine(drawing.edges.map((edge) => [edge.id, edge])));
  const lines = $derived([...ways.values()]);
  /** All there is to see, "Add a force" at its right included. */
  const whole = $derived(room && drawing.box ? { ...drawing.box, w: drawing.box.w + 156 } : null);
  const first = $derived(forest.forces[0]?.units[0]?.id ?? forest.loose[0]?.id ?? null);
  const start = $derived(drawing.zones[0] ? `zone ${drawing.zones[0].id}` : null);

  const picked = $derived(wall.state.sel?.kind === 'entity' ? wall.state.sel.id : null);
  const sideFor = (id) => sideOf(forest, spec.orbat.sides, id);
  function infoOf(id) {
    const node = forest.nodes.get(id);
    const card = cardOf(facts, lives, node, wall.day);
    const offer = node.offer && { ...node.offer, text: waiting.get(id)?.find((one) => one.id === node.offer.id)?.text ?? 'Proposed' };
    return { ...card, offer, waiting: (waiting.get(id) ?? []).filter((one) => one.id !== offer?.id) };
  }
  const nameOf = (id) => wall.nameOf(id) || forest.nodes.get(id)?.label || '';
  /** Who it is under that day: one not drawn is asked of the case. */
  const commandOf = (id) => {
    const node = forest.nodes.get(id);
    const parent = node && !node.offer ? node.parent : heldAt(facts, 'part-of', id, wall.day)?.target;
    return parent ? { id: parent, name: nameOf(parent) } : null;
  };

  // -- folds ---------------------------------------------------------------------------------

  const without = (set, id) => new Set([...set].filter((each) => each !== id));
  const foldable = $derived([...new Set([...foldOrder(days.full, lives), ...foldOrder(forest, lives)])]);
  const isFolded = (id) => plan.folded.has(id);
  function fold(id, folded) {
    opened = without(opened, id);
    turned = without(turned, id);
    void setFold(wall, id, folded);
  }
  async function foldAll(folded) {
    opened = new Set();
    turned = new Set();
    await setFolds(wall, foldable, folded);
    await tick();
    sheet?.fit();
  }
  /** Open every command over some units, for a look: the wall keeps its own folds. */
  function openTo(ids) {
    const shut = ids.flatMap((id) => above(forest, id)).filter(isFolded);
    if (shut.length) opened = new Set([...opened, ...shut]);
  }

  // -- what the days move ----------------------------------------------------------------------

  /** Lit for a moment: a card that changed, by a stamp so that it lights again. */
  let lit = $state.raw(new Map());
  let trails = $state.raw([]);
  let stamp = 0;
  const MOST = 8;
  function light(ids) {
    stamp += 1;
    lit = new Map(ids.slice(0, MOST).map((id) => [id, stamp]));
  }
  const turns = $derived.by(() => {
    const out = new Map();
    for (const { day, subject, ends } of turnsOf(facts)) {
      if (!out.has(day)) out.set(day, []);
      if (!ends || !out.get(day).includes(subject)) out.get(day).push(subject);
    }
    return out;
  });

  let last = null;
  $effect(() => {
    const now = { forest, cards: drawing.cards, day: wall.day };
    untrack(() => {
      const was = last;
      last = now;
      if (!was) return;
      const moved = [...forest.nodes.values()].filter((node) => was.forest.nodes.get(node.id) && was.forest.nodes.get(node.id).parent !== node.parent).map((node) => node.id);
      const middle = (box) => box && [box.x + box.w / 2, box.y + box.h / 2];
      if (moved.length && moved.length <= MOST) {
        trails = moved.map((id) => ({ id, from: middle(was.cards.get(id)), to: middle(now.cards.get(id)) })).filter(({ from, to }) => from && to && Math.hypot(from[0] - to[0], from[1] - to[1]) > 60);
      }
      if (was.day === now.day) return void (moved.length && light(moved));
      const [low, high] = [Math.min(was.day, now.day), Math.max(was.day, now.day)];
      const passed = [...new Set([...turns].filter(([day]) => day > low && day <= high).flatMap(([, ids]) => ids))].filter((id) => forest.nodes.has(id));
      if (passed.length && passed.length <= MOST) light(passed);
    });
  });
  const arc = ({ from: [x, y], to: [a, b] }) => `M${x} ${y}C${x} ${Math.min(y, b) - 60} ${a} ${Math.min(y, b) - 60} ${a} ${b}`;

  // a day the wall comes to rest on opens what changed on it
  $effect(() => {
    const { day } = wall;
    const wait = setTimeout(() => untrack(() => {
      const changed = (turns.get(day) ?? []).filter((id) => forest.nodes.has(id)).slice(0, MOST);
      const shut = changed.filter((id) => !drawing.cards.has(id));
      if (shut.length) turned = new Set(shut.flatMap((id) => above(forest, id)).filter((id) => spec.orbat.folds[id] !== undefined || isFolded(id)));
      if (changed.length && wall.state.peek === null && last?.settled !== day) void tick().then(() => sheet?.reveal(changed.slice(0, 3)));
      if (last) last.settled = day;
    }), 220);
    return () => clearTimeout(wait);
  });

  /** Every unit under one: none of them can command it. */
  const under = (id) => [...below(forest.nodes.get(id))].map((node) => node.id);
  const siblingsOf = (id) => {
    const { parent } = forest.nodes.get(id);
    return (parent ? forest.nodes.get(parent).units : forest.loose).map((unit) => unit.id);
  };

  // -- adding ----------------------------------------------------------------------------------

  /** `{ where: 'under' | 'over' | 'beside' | 'force', by, at }` */
  let adding = $state.raw(null);
  const pointOf = (event) => {
    const box = event.currentTarget?.getBoundingClientRect?.();
    return event.clientX || !box ? { x: event.clientX, y: event.clientY + 8 } : { x: box.left + box.width / 2, y: box.bottom + 6 };
  };
  const ask = (where, by, event) => { adding = { where, by, at: pointOf(event) }; };
  /** What the box added is brought in view, a list of them at the size it is read at. */
  async function bringIn(ids, by = null) {
    if (by) opened = new Set([...opened, by]);
    await tick();
    if (ids.length === 1) sheet?.reveal(ids);
    else sheet?.open(ids);
  }
  /** What the first box holds, kept while more is typed in it once it has drawn something. */
  let typing = $state(false);
  let filing = $state(false);
  /** A list, in the first box or from the bar: `linesIn`'s lines, each under its own. */
  const lists = {
    held: (lines) => heldLines(wall, lines),
    add: async (lines, held, onstep) => bringIn(await addLines(wall, lines, held, { onstep })),
  };
  /** Shut whichever box was asking about a unit. */
  function shut(id) {
    adding = null;
    moving = null;
    dated = false;
    ending = null;
    sheet?.regain(id);
  }

  // -- moving ----------------------------------------------------------------------------------

  /** A unit in hand: `{ id, box, x, y, dx, dy, drop }`, in the wall's own units. */
  let held = $state.raw(null);
  /** What was dropped and waits for its date: `{ id, drop, at }`. */
  let moving = $state.raw(null);
  /** A date typed in its box, which a press elsewhere does not throw away. */
  let dated = $state(false);
  let slid = false;
  const aim = $derived(held?.drop ?? moving?.drop ?? null);

  function take(event, box) {
    slid = false;
    if (event.button !== 0 || event.pointerType === 'touch') return;
    const { camera } = sheet;
    const [x, y] = [event.clientX, event.clientY];
    let at = { clientX: x, clientY: y };
    let release = null;
    let frame = 0;
    const follow = () => {
      const to = camera.toWorld(at.clientX, at.clientY);
      held = { ...held, ...to, drop: dropAt(drawing, forest, box.id, to.x, to.y) };
    };
    // near an edge the wall comes along
    const drift = () => {
      const rim = 44;
      const push = (value, size) => (value < rim ? rim - value : value > size - rim ? size - rim - value : 0) / 4;
      const from = camera.toScreen(held.x, held.y);
      const [dx, dy] = [push(from.x, camera.width), push(from.y, camera.height)];
      if (dx || dy) {
        camera.panBy(dx, dy);
        follow();
      }
      frame = requestAnimationFrame(drift);
    };
    const move = (e) => {
      if (!held && Math.hypot(e.clientX - x, e.clientY - y) < CLICK_SLOP) return;
      at = e;
      if (!held) {
        slid = true;
        release = wall.hold();
        const grip = camera.toWorld(x, y);
        held = { id: box.id, box, dx: grip.x - box.x, dy: grip.y - box.y, x: grip.x, y: grip.y, drop: null };
        frame = requestAnimationFrame(drift);
      }
      follow();
    };
    const end = (e) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      window.removeEventListener('keydown', cancel, true);
      cancelAnimationFrame(frame);
      release?.();
      // the days may have turned under it since it last moved
      if (held) follow();
      const { drop } = held ?? {};
      held = null;
      if (drop && e.type === 'pointerup') land(box.id, drop, { x: e.clientX, y: e.clientY });
    };
    const cancel = (e) => {
      if (e.key !== 'Escape') return;
      e.stopPropagation();
      end(e);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    window.addEventListener('keydown', cancel, true);
  }
  function land(id, drop, at) {
    if (drop.same) reorder(wall, forest, drop.parent, id, drop.next).catch(say);
    else moving = { id, drop, at };
  }
  async function move(how) {
    const { id, drop } = moving;
    if (drop.parent) openTo([drop.parent]);
    if (drop.parent && isFolded(drop.parent)) opened = new Set([...opened, drop.parent]);
    await moveUnit(wall, forest, id, { to: drop.parent, ...how, ...(drop.kind === 'beside' ? { next: drop.next } : {}) });
    await tick();
    sheet?.reveal([id]);
  }
  const aimWords = $derived.by(() => {
    if (!held) return '';
    const { drop } = held;
    if (!drop) return 'Drop it on a unit or a force';
    if (drop.kind === 'out') return `Out of ${commandOf(held.id)?.name ?? 'its command'}`;
    if (drop.kind === 'under') return `Under ${nameOf(drop.parent)}`;
    return drop.same ? 'Here in the order' : drop.parent ? `Here, under ${nameOf(drop.parent)}` : 'Here, under no command';
  });

  // -- menus -----------------------------------------------------------------------------------

  let menu = $state.raw(null);
  /** `{ id, at, anchor }`: choosing the command a unit goes to. */
  let choosing = $state.raw(null);
  let ending = $state.raw(null);
  /** `{ id, name }`: a unit to delete from the case, once asked. */
  let deleting = $state.raw(null);
  /** The proposals of one unit, open under its card. */
  let answering = $state.raw(null);

  function openMenu(event, id) {
    event.preventDefault();
    event.stopPropagation();
    const at = pointOf(event);
    const anchor = event.currentTarget;
    const node = forest.nodes.get(id);
    const force = node.depth === 0;
    const parent = commandOf(id);
    const siblings = siblingsOf(id);
    const place = siblings.indexOf(id);
    const roots = spec.orbat.roots.indexOf(id);
    const items = [
      { label: 'Add a unit under it', icon: 'plus', run: () => (adding = { where: 'under', by: id, at }) },
      !force && { label: 'Add a unit beside it', icon: 'plus', run: () => (adding = { where: 'beside', by: id, at }) },
      { label: 'Add a unit over it', icon: 'plus', run: () => (adding = { where: 'over', by: id, at }) },
      'sep',
      { label: 'Move under…', icon: 'arrowRight', title: 'Or drag its card there', run: () => (choosing = { id, at, anchor }) },
      parent && { label: `Take out of ${parent.name}`, icon: 'unlink', run: () => (moving = { id, drop: { kind: 'out', parent: null }, at }) },
      !force && place > 0 && { label: 'Move it before', icon: 'chevronLeft', run: () => reorder(wall, forest, parent?.id ?? null, id, siblings[place - 1]).catch(say) },
      !force && place < siblings.length - 1 && { label: 'Move it after', icon: 'chevronRight', run: () => reorder(wall, forest, parent?.id ?? null, id, siblings[place + 2] ?? null).catch(say) },
      force && roots > 0 && { label: 'Move it left', icon: 'chevronLeft', run: () => shiftForce(wall, id, -1) },
      force && roots >= 0 && roots < spec.orbat.roots.length - 1 && { label: 'Move it right', icon: 'chevronRight', run: () => shiftForce(wall, id, 1) },
      !force && !parent && { label: 'Make it a force of its own', icon: 'flag', run: () => raise(wall, id) },
      'sep',
      !force && node.units.length > 0 && { label: isFolded(id) ? 'Unfold' : 'Fold', icon: isFolded(id) ? 'chevronDown' : 'chevronUp', keys: 'Space', run: () => fold(id, !isFolded(id)) },
      !node.gone && { label: 'It ended…', icon: 'noMark', title: 'Destroyed, disbanded or merged into another, from a day on', run: () => (ending = { id, at }) },
      { label: 'Take off this wall', icon: 'eyeOff', keys: 'Del', title: 'With all that is under it. The case keeps them', run: () => leave(id) },
      { label: 'Delete from the case', icon: 'trash', danger: true, title: 'What is under it stays in the case', run: () => (deleting = { id, name: nameOf(id) }) },
    ].filter(Boolean);
    menu = { at, title: nameOf(id), items: items.filter((item, i) => item !== 'sep' || (items[i - 1] !== 'sep' && i < items.length - 1)) };
  }
  function leave(id) {
    if (picked === id) wall.pick(null);
    void hide(wall, forest, id);
  }
  const answer = (act) => act.catch(say);

  // -- keys ------------------------------------------------------------------------------------

  function onkey(event, id) {
    if (event.key === 'Escape' && (picked || wall.state.sel)) {
      wall.pick(null);
      return true;
    }
    if (!id || event.ctrlKey || event.metaKey || event.altKey || !event.target.closest('[data-card]')) return false;
    if (event.key === ' ') {
      if (forest.nodes.get(id)?.units.length) fold(id, !isFolded(id));
      return true;
    }
    if (event.key === 'Delete' || event.key === 'Backspace') {
      leave(id);
      return true;
    }
    return false;
  }

  // -- what the bar and the other panels ask of it -----------------------------------------------

  const factOf = (id) => facts.claims.get(id)?.about ?? facts.scene.links.find((link) => link.id === id)?.[facts.scene.links.find((link) => link.id === id).type === 'leads' ? 'to' : 'from'] ?? id;
  /** Bring a unit in view, opening what it is folded in; or the unit a fact is about. */
  async function reveal(what) {
    const id = factOf(what);
    if (!forest.nodes.has(id)) return false;
    openTo([id]);
    await tick();
    sheet?.reveal(forest.nodes.get(id)?.depth === 0 ? [`zone ${id}`] : [id]);
    light([id]);
    return true;
  }
  /** A unit found in the bar: shown where it stands, or put on the wall as a force or on its own. `on` is the wall as an act of several steps is given it. */
  async function bring(id, { on = wall } = {}) {
    const here = wall.mark();
    if (await reveal(id)) return void wall.pick('entity', id);
    if (!here()) return;
    const other = days.forests.filter((each) => each.nodes.has(id)).sort((a, b) => Math.abs(a.day - wall.day) - Math.abs(b.day - wall.day))[0];
    const label = wall.nameOf(id) || 'It';
    if (other) {
      wall.setDay(other.day);
      toast(`${label} is on this wall on ${dayText(other.day)}, not on the day you were reading.`);
      await tick();
      return void (await reveal(id));
    }
    const small = (wall.entity(id)?.attrs?.echelon ?? null) !== null && tree.under.get(id) === undefined;
    await (small ? addLoose(on, { id, label }) : addForce(on, { id, label }));
    await tick();
    await reveal(id);
  }

  function draw() {
    const cards = [...drawing.cards.values()].map(({ id, x, y, w, h }) => {
      const { inside } = all.get(id);
      const card = cardOf(facts, lives, forest.nodes.get(id), wall.day);
      const under = card.gone ? card.ended : strengthWords(all.get(id)) || card.leader?.label || card.kind;
      return { id, kind: card.isUnit ? 'unit' : 'organization', name: card.name, under: under ?? '', gone: card.gone, x, y, w, h, folded: isFolded(id) && inside.units ? { count: inside.units, lost: inside.lost, news: inside.news || inside.disputed } : null };
    });
    return {
      box: drawing.box,
      zones: drawing.zones.map(({ id, x, y, w, h }) => ({ id, x, y, w, h, title: id === LOOSE ? 'Under no command' : nameOf(id), under: sumOf(id === LOOSE ? null : all.get(id)), side: spec.orbat.sides[id] ?? null, tint: null })),
      cards,
      edges: drawing.edges.map(({ id, from, to, points }) => {
        const up = heldAt(facts, 'part-of', id, wall.day);
        const offered = forest.nodes.get(id).offer;
        return { id, kind: 'rank', path: pathOf(points), from, to, label: '', lx: points.at(-1)[0], ly: points.at(-1)[1], confidence: up?.confidence ?? 0, waiting: Boolean(offered), disputed: Boolean(up?.disputed), side: sideFor(id) };
      }),
    };
  }

  const TOOLS = $derived([
    { id: 'unfold', icon: 'chevronDown', title: 'Unfold all', words: 'Unfold all', disabled: !plan.folded.size, run: () => foldAll(false) },
    { id: 'fold', icon: 'chevronUp', title: 'Fold all', words: 'Fold all', disabled: !foldable.some((id) => !plan.folded.has(id) && forest.nodes.get(id)?.units.length), run: () => foldAll(true) },
    ...(spec.orbat.hidden.length ? [{ id: 'hidden', icon: 'eyeOff', title: `Show ${many(spec.orbat.hidden.length, 'unit')} taken off this wall`, run: () => showHidden(wall) }] : []),
  ]);
  untrack(() => oncanvas({
    reveal, add: bring,
    /** Units pasted in the bar as a list (`linesIn`'s lines), each filed under its own. */
    list: async (lines) => {
      const here = wall.mark();
      const held = await lists.held(lines);
      if (here()) await lists.add(lines, held);
    },
    fit: (ids = null) => sheet?.fit(ids),
    zoom: (factor) => sheet?.zoom(factor),
    visible: () => sheet?.camera.visible(),
    drawing: draw,
    takes: ['organization'],
    levels: true,
    get tools() { return bare ? [] : TOOLS; },
  }));
</script>

{#snippet zone(box)}
  {@const node = forest.nodes.get(box.of)}
  {#if box.loose}
    <ZoneHead loose {show} aimed={aim?.kind === 'out'} />
  {:else if node}
    <ZoneHead card={infos.get(node.id)} all={all.get(node.id)} side={spec.orbat.sides[node.id] ?? null} empty={box.empty} w={box.w} picked={picked === node.id} {show}
      aimed={aim?.kind === 'under' && aim.parent === node.id}
      onpick={() => wall.pick('entity', node.id)} onside={(side) => setSide(wall, node.id, side)} onadd={(event) => ask('under', node.id, event)} onmenu={(event) => openMenu(event, node.id)} />
  {/if}
{/snippet}

{#snippet line(way, drawn)}
  {@const up = ties.get(way.id)}
  {@const side = sideFor(way.id)}
  <path class="rank c{up?.confidence ?? 0}" class:picked={wall.state.sel && wall.state.sel.id === (up?.statement ?? up?.link)} class:offered={!up} class:faded={held?.id === way.id} style:--of={side ? `var(--side-${side})` : 'var(--text-3)'} use:drawn={way} />
  <path class="hit" role="presentation" use:drawn={way} onclick={() => up && (up.statement ? wall.pick('statement', up.statement) : wall.pick('link', up.link))} />
{/snippet}

{#snippet card(box, active)}
  {@const node = forest.nodes.get(box.id)}
  {#if node}
    {@const info = infos.get(box.id)}
    <UnitCard card={info} big={box.big} short={box.h < CARD.small} side={sideFor(box.id)} all={all.get(box.id)} folded={isFolded(box.id)} holds={node.units.length > 0} picked={picked === box.id} {active}
      site={sites && (box.big || sites.has(box.id)) && !info.gone ? info.base?.label ?? '' : null} {show} waiting={info.waiting} doubts={info.disputed.length ? disputes(facts, box.id, wall.day) : []}
      faded={held?.id === box.id} aimed={aim?.kind === 'under' && aim.parent === box.id}
      onpress={(event) => take(event, box)} oncard={() => { if (!slid) wall.pick('entity', box.id); }} onmenu={(event) => openMenu(event, box.id)}
      onfold={() => fold(box.id, !isFolded(box.id))} onadd={(where, event) => ask(where, box.id, event)}
      onwaiting={(event) => (answering = { id: box.id, anchor: event.currentTarget })}
      onkeep={() => answer(keepProposal(wall, info.offer, box.id))} ondrop={() => answer(dropProposal(wall, info.offer))} />
  {/if}
{/snippet}

{#snippet over()}
  {#if trails.length}
    {#key trails}<svg class="trails" width="1" height="1" aria-hidden="true">{#each trails as trail (trail.id)}<path d={arc(trail)} />{/each}</svg>{/key}
  {/if}
  {#if aim?.line}<span class="slot" style:left="{aim.line.x}px" style:top="{aim.line.y}px" style:width="{aim.line.w}px" style:height="{aim.line.h}px"></span>{/if}
  {#if drawing.box}
    <button type="button" class="more-force" style:left="{drawing.box.w + 24}px" onclick={(event) => ask('force', null, event)}><Icon name="plus" size={14} />Add a force</button>
  {/if}
  {#if held && infos.has(held.id)}
    <div class="held" style:left="{held.x - held.dx}px" style:top="{held.y - held.dy}px" style:width="{held.box.w}px" style:height="{held.box.h}px">
      <UnitCard card={infos.get(held.id)} big={held.box.big} short={held.box.h < CARD.small} side={sideFor(held.id)} all={all.get(held.id)} {show} />
    </div>
    <span class="says" class:nowhere={!held.drop} style:left="{held.x}px" style:top="{held.y}px" style:transform="scale({1 / (sheet?.camera.k ?? 1)}) translate(14px, 18px)" role="status">{aimWords}</span>
  {/if}
{/snippet}

<TreeCanvas bind:this={sheet} {wall} part="orbat" label="Order of battle" {boxes} {lines} busy={Boolean(held)} {whole} {first} {start} {lit} {zone} {card} {line} {over} {onkey} onground={() => wall.pick(null)}>
  <StartTree asks={bare} busy={typing || filing} title="Which force is this about?" words="Pick one of the case, with all that stands under it, type a new one, or paste a list: what is indented goes under the line above it.">
    <AddCard caseId={wall.state.caseId} fresh={[wall.state.scene, wall.state.redos]} placeholder="An army, a company, a group…" {lists} bind:dirty={typing} bind:filing onadd={(unit) => addForce(wall, unit)} onclose={bare ? null : () => {}} />
  </StartTree>
</TreeCanvas>

<ContextMenu {menu} onclose={() => (menu = null)} />

{#if adding}
  <AddUnit {wall} {forest} where={adding.where} by={adding.by} at={adding.at} side={adding.by ? sideFor(adding.by) : null}
    exclude={adding.by ? [adding.by, ...above(forest, adding.by), ...(adding.where === 'over' ? under(adding.by) : [])] : []}
    onadded={(ids, { where, by }) => bringIn(ids, where === 'under' ? by : null)} onclose={() => shut(adding?.by)} />
{/if}
{#if choosing}
  <PickOne caseId={wall.state.caseId} anchor={choosing.anchor} types={['organization']} exclude={[choosing.id, commandOf(choosing.id)?.id, ...under(choosing.id)].filter(Boolean)} label="Move {nameOf(choosing.id)} under" make={[]}
    onpick={(to) => (moving = { id: choosing.id, drop: { kind: 'under', parent: to.id, line: null }, at: choosing.at })} onclose={() => (choosing = null)} />
{/if}
{#if moving}
  <FloatingMenu at={moving.at} width={290} role="dialog" label="Since when" stays={dated} onclose={() => shut(moving?.id)}>
    <MoveUnit {wall} unit={nameOf(moving.id)} dated={facts.said.has(`part-of ${moving.id}`)} bind:dirty={dated}
      from={commandOf(moving.id)?.name ?? null} to={moving.drop.parent ? nameOf(moving.drop.parent) || wall.entity(moving.drop.parent)?.label || 'that unit' : null} onmove={move} onclose={() => shut(moving?.id)} />
  </FloatingMenu>
{/if}
{#if ending}
  <FloatingMenu at={ending.at} width={310} role="dialog" label="How {nameOf(ending.id)} ended" onclose={() => shut(ending?.id)}>
    <ChangeForm {wall} id={ending.id} kind="ended" ondone={() => shut(ending?.id)} onclose={() => shut(ending?.id)} />
  </FloatingMenu>
{/if}
{#if deleting}
  <DeleteOne {wall} {...deleting} onclose={() => { const { id } = deleting; deleting = null; sheet?.regain(id); }} />
{/if}
{#if answering}
  {@const list = (waiting.get(answering.id) ?? []).filter((one) => one.id !== forest.nodes.get(answering.id)?.offer?.id)}
  {#if list.length}
    <FloatingMenu anchor={answering.anchor} width={300} role="dialog" label="Proposed for {nameOf(answering.id)}" onclose={() => (answering = null)}>
      {#each list as one (one.id)}
        <div class="proposal">
          <span dir="auto">{one.text}</span>
          <button type="button" class="btn btn-xs" onclick={() => answer(keepProposal(wall, one, answering.id))}>Keep</button>
          <button type="button" class="btn btn-xs btn-ghost" onclick={() => answer(dropProposal(wall, one))}>Drop</button>
        </div>
      {/each}
    </FloatingMenu>
  {/if}
{/if}

<style>
  .rank {
    fill: none;
    stroke: var(--of);
    stroke-width: 1.3;
    opacity: 0.8;
    transition: opacity 0.18s;
  }
  .rank.c3 { stroke-width: 2; }
  .rank.c1,
  .rank.offered { stroke-dasharray: 4 5; }
  .rank.picked { stroke: var(--accent); stroke-width: 2.6; opacity: 1; }
  .rank.faded { opacity: 0.2; }
  .hit {
    fill: none;
    stroke: transparent;
    stroke-width: 12;
    pointer-events: stroke;
    cursor: pointer;
  }
  .trails {
    position: absolute;
    z-index: 4;
    top: 0;
    left: 0;
    overflow: visible;
    pointer-events: none;
    animation: gone 1.9s 0.2s ease-in forwards;
  }
  .trails path {
    fill: none;
    stroke: var(--accent);
    stroke-width: 2.6;
    stroke-dasharray: 0.1 8;
    stroke-linecap: round;
  }
  @keyframes gone {
    50% { opacity: 1; }
    100% { opacity: 0; }
  }
  .slot {
    position: absolute;
    z-index: 5;
    border-radius: 2px;
    background: var(--accent);
    pointer-events: none;
  }
  .held {
    position: absolute;
    z-index: 6;
    filter: drop-shadow(0 18px 28px rgba(0, 0, 0, 0.45));
    pointer-events: none;
  }
  .says {
    position: absolute;
    z-index: 7;
    padding: 4px 9px;
    border-radius: var(--r-md);
    background: var(--accent);
    color: var(--accent-text);
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
    transform-origin: 0 0;
    pointer-events: none;
  }
  .says.nowhere {
    background: var(--bg-3);
    color: var(--text-2);
  }
  .more-force {
    position: absolute;
    top: 0;
    display: flex;
    align-items: center;
    gap: 7px;
    height: 44px;
    padding: 0 16px;
    border: 1px dashed var(--border-strong);
    border-radius: 8px;
    background: color-mix(in srgb, var(--bg-0) 70%, transparent);
    color: var(--text-2);
    font-size: 13px;
    white-space: nowrap;
    cursor: pointer;
  }
  .more-force:hover {
    border-color: var(--text-2);
    color: var(--text-1);
  }
  .proposal { display: flex; align-items: center; gap: 6px; padding: 5px 6px; font-size: var(--fs-sm); }
  .proposal span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
</style>
