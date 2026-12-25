<script>
  /**
   * The order of battle: each force in its zone, its units under their commands, at the day the
   * wall is read.
   *
   * Nothing here is drawn by hand. The case says who stands under whom and when, this wall says
   * which forces to show, on whose side, in what order and what is folded, and
   * `lib/wall/orbat*.js` lays it out. A unit dropped on another command goes there at once and is
   * offered its date, unless the case dates where it stood: then since when is asked first. What a
   * turn of the days moves is seen moving.
   *
   * The bar, the ground and the cards put new ones on the wall by the same box (`orbat/AddUnit`).
   */
  import { tick, untrack } from 'svelte';
  import ContextMenu from '../../components/ContextMenu.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import Icon from '../../components/Icon.svelte';
  import { listenForPaste } from '../../lib/clipboardPaste.js';
  import { carriesOutsideFiles } from '../../lib/drag.js';
  import { toast, uiState } from '../../lib/state.svelte.js';
  import { around } from '../../lib/wall/camera.svelte.js';
  import { createCarry } from '../../lib/wall/carry.svelte.js';
  import { dayText, many } from '../../lib/wall/cardFacts.js';
  import { heldAt, today, turnsOf } from '../../lib/wall/day.js';
  import { DRAFT, createNoting } from '../../lib/wall/noting.svelte.js';
  import { drawOrbat, planOrbat, readDays } from '../../lib/wall/orbat.js';
  import {
    addForce, addLoose, dropProposal, hide, keepProposal, lower, movedWords, moveUnit, placeForce, raise, reorder, setFold, setFolds, setSide, shiftForce, showHidden,
  } from '../../lib/wall/orbatActs.js';
  import { cardOf, disputes, proposalsOf, sideOf, strengthWords, sumOf } from '../../lib/wall/orbatCards.js';
  import { dropAt, thingAt } from '../../lib/wall/orbatDrop.js';
  import { addLines, heldLines } from '../../lib/wall/orbatLines.js';
  import { above, foldOrder, roomOf } from '../../lib/wall/orbatFold.js';
  import { CARD, LOOSE, pathOf } from '../../lib/wall/orbatLayout.js';
  import { below, readLives, readOut, readTree } from '../../lib/wall/orbatTree.js';
  import { forcesShown } from '../../lib/wall/seeds.js';
  import { steady } from '../../lib/wall/steady.js';
  import ChangeForm from './card/ChangeForm.svelte';
  import PickOne from './card/PickOne.svelte';
  import EmptyWall from './make/EmptyWall.svelte';
  import WallNote from './make/WallNote.svelte';
  import AddUnit from './orbat/AddUnit.svelte';
  import Crest from './orbat/Crest.svelte';
  import DeleteOne from './orbat/DeleteOne.svelte';
  import MoveUnit from './orbat/MoveUnit.svelte';
  import TreeCanvas from './orbat/TreeCanvas.svelte';
  import UnitCard from './orbat/UnitCard.svelte';
  import ZoneHead from './orbat/ZoneHead.svelte';

  let { wall, oncanvas = () => {} } = $props();

  let sheet = $state.raw(null);
  const noting = createNoting(untrack(() => wall), 'orbat');
  const say = (error) => toast(error.message, 'danger');

  // -- what is drawn -------------------------------------------------------------------------

  const facts = $derived(wall.facts);
  const tree = $derived(readTree(facts));
  const lives = $derived(readLives(facts));
  const waiting = $derived(proposalsOf(facts));
  /** The forces it draws: those the wall was given, else those its cards make. */
  const spec = $derived.by(() => {
    const { orbat, people } = wall.state.spec;
    const shown = $state.snapshot(forcesShown(facts, { orbat, people }));
    return { orbat: { ...shown, notes: noting.list(shown.notes, facts.scene.entities) } };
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
  const kept = $derived(sameBox([
    ...drawing.zones.map((zone) => ({ ...zone, id: `zone ${zone.id}`, of: zone.id, zone: true })), ...drawing.cards.values(),
    ...drawing.notes.map((note) => ({ ...note, note: true, over: note.id === noting.writing })),
  ].map((box) => [box.id, box])));
  const boxes = $derived([...kept.values()]);
  const ways = $derived(sameLine(drawing.edges.map((edge) => [edge.id, edge])));
  const lines = $derived([...ways.values()]);
  const words = $derived(new Map(spec.orbat.notes.map((note) => [note.id, note.text])));
  /** All there is to see, where the next force would stand included. */
  const whole = $derived(room && drawing.box ? around([drawing.box, drawing.spare]) : null);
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
    const parent = node?.parent && !node.offer ? node.parent : heldAt(facts, 'part-of', id, wall.day)?.target;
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

  /** `{ where: 'under' | 'over' | 'beside' | 'force' | 'loose', by, beside, list }`: `beside` is what it was asked from, null when it is docked. */
  let adding = $state.raw(null);
  let adder = $state();
  /** What is typed in its field. */
  let typed = $state('');
  const pointOf = (event) => {
    const box = event.currentTarget?.getBoundingClientRect?.();
    return event.clientX || !box ? { x: event.clientX, y: event.clientY + 8 } : { x: box.left + box.width / 2, y: box.bottom + 6 };
  };
  const rectAt = (x, y) => ({ left: x, right: x, top: y - 40 });
  const onWall = (id) => Boolean(id && forest.nodes.has(id));
  /** The box of a force is its zone. */
  const boxOf = (id) => (forest.nodes.get(id)?.depth === 0 ? `zone ${id}` : id);
  /** Open the box that adds: asked for from a card it stands beside it, else at the left of the wall. */
  function ask(where, by = null, { beside = null, list = false } = {}) {
    if (!adding) typed = '';
    adding = { where, by, beside, list };
    if (picked) wall.pick(null);
  }
  const askBeside = (where, by) => ask(where, by, { beside: sheet?.placeOf(boxOf(by)) });
  /** Where the bar puts a new unit: under the one picked, or under the only force there is. */
  function askUnit() {
    const by = onWall(picked) ? picked : forest.forces.length === 1 ? forest.forces[0].id : null;
    ask(by ? 'under' : bare ? 'force' : 'loose', by);
  }
  /** A name found nowhere: it is in the field of the box that creates, for wherever it was open on. */
  function create(name) {
    if (!adding || adding.list) askUnit();
    typed = name;
  }
  const askList = (text = true) => ask(onWall(picked) ? 'under' : 'force', onWall(picked) ? picked : null, { list: text });
  /** While the box is open, what is pressed on the wall says where the next one goes. */
  function press(id) {
    if (!adding || (adding.where === 'force' && !adding.list)) return void wall.pick('entity', id);
    adding = { ...adding, where: ['force', 'loose'].includes(adding.where) ? 'under' : adding.where, by: id };
  }
  // the one it was adding to left the wall, by Undo or a turn of the days
  $effect(() => {
    const by = adding?.by;
    if (by && !forest.nodes.has(by)) untrack(() => { adding = { ...adding, where: bare || adding.list ? 'force' : 'loose', by: null, beside: null }; });
  });
  async function added(ids, { where, by }) {
    if (where === 'force' && adding && !adding.list) adding = { where: 'under', by: ids[0], beside: null, list: false };
    await bringIn(ids, where === 'under' ? by : null);
  }
  /** What the box added is brought in view, a list of them at the size it is read at. */
  async function bringIn(ids, by = null) {
    if (by) opened = new Set([...opened, by]);
    await tick();
    if (ids.length === 1) sheet?.follow([boxOf(ids[0])]);
    else sheet?.open(ids);
    light(ids);
  }

  // -- notes and crests --------------------------------------------------------------------------

  let crest = $state();
  function note(on = null) {
    if (on) openTo([on]);
    noting.start({ on });
    void tick().then(() => sheet?.reveal([DRAFT]));
  }

  /** The card or the force a picture from outside is over. */
  let wearing = $state(null);
  /** The unit or the force under a point of the window, null for the ground. */
  function underPoint(clientX, clientY) {
    const { x, y } = sheet.camera.toWorld(clientX, clientY);
    return aboutAt(x, y).parent;
  }
  function dragover(event) {
    if (!carriesOutsideFiles(event)) return;
    wearing = underPoint(event.clientX, event.clientY);
    if (wearing) event.preventDefault();
  }
  function drop(event) {
    const id = wearing;
    wearing = null;
    if (!id || !event.dataTransfer?.files.length) return;
    event.preventDefault();
    void crest.wear(id, event.dataTransfer.files);
  }
  $effect(() => {
    if (uiState.tool !== 'wall') return undefined;
    return listenForPaste((payload) => {
      if (payload.kind !== 'image') {
        if (/\S\s*\n\s*\S/.test(payload.text ?? '')) askList(payload.text);
      } else if (onWall(picked)) void crest.wear(picked, [payload.file]);
      else toast('Pick a force or a unit first: a picture pasted here is its crest.');
    });
  });

  /** Shut whichever box was asking about a unit. */
  function shut(id) {
    adding = null;
    moving = null;
    dated = false;
    ending = null;
    sheet?.regain(id);
  }

  // -- moving ----------------------------------------------------------------------------------

  const carry = createCarry({ camera: () => sheet.camera, hold: () => wall.hold(), whole: () => whole });
  const held = $derived(carry.held);
  /** What was dropped and waits for its date: `{ id, drop, at, later }`, `later` for one that stands there already. */
  let moving = $state.raw(null);
  /** A date typed in its box, which a press elsewhere does not throw away. */
  let dated = $state(false);
  /** Where a new one from the bar would land. */
  let landing = $state.raw(null);
  const next = $derived(adding && (adding.by || adding.where === 'loose') ? { kind: adding.by ? 'under' : 'loose', parent: adding.by, line: null } : null);
  const aim = $derived(held?.drop ?? moving?.drop ?? landing ?? next);
  const aimed = (id) => Boolean(aim?.parent === id && !aim.line) || wearing === id;
  /** Where "Under no command" is offered while nothing stands there. */
  const waits = $derived(forest.loose.length ? null : { ...drawing.spare, y: drawing.spare.y + drawing.spare.h + 12 });
  const offered = $derived(held?.what === 'unit' || landing?.what === 'unit' || (adding?.where === 'loose' && !bare));

  /** `what` is in the hand, drawn as `box`. */
  const take = (event, box, id = box.id) => carry.take(event, { ...box, id }, {
    what: 'unit', aim: (x, y) => dropAt(drawing, forest, id, x, y, { loose: waits }), land: (drop, at) => land(id, drop, at),
  });
  /** A force in the hand is its name, not the whole of its zone. */
  function takeForce(event, box) {
    if (!event.target.closest('.tools, .crest')) take(event, { ...box, w: CARD.w, h: CARD.small, big: false }, box.of);
  }
  function aboutAt(x, y) {
    const thing = thingAt(drawing, x, y);
    return { kind: 'about', parent: thing?.card?.id ?? (thing?.zone && !thing.zone.loose ? thing.zone.id : null), line: null };
  }
  const takeNote = (event, box) => carry.take(event, box, {
    what: 'note',
    aim: (x, y) => { const to = aboutAt(x, y); return to.parent === box.on ? null : to; },
    land: ({ parent }) => noting.move(box.id, { on: parent }).catch(say),
  });

  /**
   * Put a unit where it was let go. It moves at once and its date is offered after; one the case
   * dates, or has under a command this wall does not show, is asked about before anything changes.
   */
  function land(id, drop, at) {
    if (drop.same) return void reorder(wall, forest, drop.parent, id, drop.next).catch(say);
    if (drop.kind === 'order') return void placeForce(wall, id, drop.next).catch(say);
    const command = heldAt(facts, 'part-of', id, wall.day)?.target ?? null;
    if (!drop.parent && !command) return void (drop.kind === 'force' ? raise : lower)(wall, id, sideFor(id)).catch(say);
    if (facts.said.has(`part-of ${id}`) || (command && command !== forest.nodes.get(id)?.parent)) moving = { id, drop, at };
    else void shift(id, drop).catch(say);
    return undefined;
  }
  async function shift(id, drop) {
    const label = movedWords(nameOf(id), drop.parent && { label: nameOf(drop.parent) }, drop.kind === 'force');
    const where = drop.parent ? `under ${nameOf(drop.parent)}` : drop.kind === 'force' ? 'a force of its own' : 'under no command';
    const here = wall.mark();
    await place(id, drop, { mistake: true });
    if (!here()) return;
    const undo = wall.undoLast(label);
    toast(`${nameOf(id)} is ${where} now.`, 'info', 9000, [
      { label: 'Since when?', onClick: () => { if (here()) moving = { id, drop, later: { label, undo }, at: belowCard(id) }; } },
      { label: 'Undo', onClick: undo },
    ]);
  }
  function belowCard(id) {
    const box = sheet?.placeOf(boxOf(id));
    return box ? { x: box.left, y: Math.min(box.bottom, box.top + 100) + 8 } : { x: innerWidth / 2 - 145, y: innerHeight / 3 };
  }
  async function place(id, drop, how) {
    if (drop.parent) openTo([drop.parent]);
    if (drop.parent && isFolded(drop.parent)) opened = new Set([...opened, drop.parent]);
    await moveUnit(wall, forest, id, { to: drop.parent, force: drop.kind === 'force', side: sideFor(id), ...how, ...(drop.kind === 'beside' ? { next: drop.next } : {}) });
    await tick();
    sheet?.follow([boxOf(id)]);
  }
  /** Given its day after the fact, the move is made again with it: where it stood before is still said. */
  async function move(how) {
    const { id, drop, later } = moving;
    if (later && wall.undoLabel === later.label) await later.undo();
    await place(id, drop, how);
  }
  const aimWords = $derived.by(() => {
    if (!held) return '';
    const { drop } = held;
    if (held.what === 'note') return !drop ? 'Where it was' : drop.parent ? `About ${nameOf(drop.parent)}` : 'On its own';
    if (!drop) return 'Drop it on a unit or a force';
    if (drop.kind === 'force') return 'A force of its own';
    if (drop.kind === 'under') return `Under ${nameOf(drop.parent)}`;
    if (drop.kind === 'order' || drop.same) return 'Here in the order';
    return drop.parent ? `Here, under ${nameOf(drop.parent)}` : 'Under no command';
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
      { label: 'Change it', icon: 'edit', run: () => wall.pick('entity', id) },
      { label: wall.entity(id)?.picture ? 'Change its crest' : 'Add its crest', icon: 'shield', title: 'Or drop a picture on it', run: () => crest.ask(id, at, anchor) },
      { label: 'Add a note', icon: 'note', title: 'Only on this wall', run: () => note(id) },
      'sep',
      { label: 'Add a unit under it', icon: 'plus', keys: '+', run: () => askBeside('under', id) },
      !force && { label: 'Add a unit beside it', icon: 'plus', run: () => askBeside('beside', id) },
      { label: 'Add a unit over it', icon: 'plus', run: () => askBeside('over', id) },
      'sep',
      { label: 'Move under…', icon: 'arrowRight', title: 'Or drag its card there', run: () => (choosing = { id, at, anchor }) },
      parent && { label: `Take out of ${parent.name}`, icon: 'unlink', run: () => land(id, { kind: 'loose', parent: null }, at) },
      !force && place > 0 && { label: 'Move it before', icon: 'chevronLeft', run: () => reorder(wall, forest, parent?.id ?? null, id, siblings[place - 1]).catch(say) },
      !force && place < siblings.length - 1 && { label: 'Move it after', icon: 'chevronRight', run: () => reorder(wall, forest, parent?.id ?? null, id, siblings[place + 2] ?? null).catch(say) },
      force && roots > 0 && { label: 'Move it left', icon: 'chevronLeft', run: () => shiftForce(wall, id, -1) },
      force && roots >= 0 && roots < spec.orbat.roots.length - 1 && { label: 'Move it right', icon: 'chevronRight', run: () => shiftForce(wall, id, 1) },
      !force && { label: 'Make it a force of its own', icon: 'flag', run: () => land(id, { kind: 'force', parent: null }, at) },
      'sep',
      !force && node.units.length > 0 && { label: isFolded(id) ? 'Unfold' : 'Fold', icon: isFolded(id) ? 'chevronDown' : 'chevronUp', keys: 'Space', run: () => fold(id, !isFolded(id)) },
      !node.gone && { label: 'It ended…', icon: 'noMark', title: 'Destroyed, disbanded or merged into another, from a day on', run: () => (ending = { id, at }) },
      { label: 'Take off this wall', icon: 'eyeOff', keys: 'Del', title: 'With all that is under it. The case keeps them', run: () => leave(id) },
      { label: 'Delete from the case', icon: 'trash', danger: true, title: 'What is under it stays in the case', run: () => (deleting = { id, name: nameOf(id) }) },
    ].filter(Boolean);
    menu = { at, title: nameOf(id), items: items.filter((item, i) => item !== 'sep' || (items[i - 1] !== 'sep' && i < items.length - 1)) };
  }
  function noteMenu(event, box) {
    event.preventDefault();
    event.stopPropagation();
    menu = { at: pointOf(event), items: noting.items(box, { about: nameOf(box.on) }) };
  }
  function leave(id) {
    if (picked === id) wall.pick(null);
    void hide(wall, forest, id);
  }
  /** What the ground offers, there; the ground of a force has the force's own menu. */
  function groundMenu(event) {
    event.preventDefault();
    const { clientX: x, clientY: y } = event;
    const id = underPoint(x, y);
    if (id) return openMenu(event, id);
    const beside = rectAt(x, y);
    menu = { at: { x, y }, items: [
      { label: 'New force', icon: 'flag', run: () => ask('force', null, { beside }) },
      { label: 'New unit', icon: 'shield', title: 'Under no command yet', run: () => ask('loose', null, { beside }) },
      { label: 'New note', icon: 'note', run: () => note() },
      { label: 'Paste a list', icon: 'stack', run: () => askList() },
      ...(bare ? [] : ['sep', { label: 'See the whole wall', icon: 'maximize', keys: '0', run: () => sheet?.fit() }]),
    ] };
    return undefined;
  }
  /** Pressed twice, the ground makes one there: a unit in a force's zone, else a force. */
  function groundTwice(event) {
    if (event.target.closest('button, input, textarea, [data-box], [data-grip]')) return;
    const { clientX: x, clientY: y } = event;
    const id = underPoint(x, y);
    ask(id ? 'under' : 'force', id, { beside: rectAt(x, y) });
  }
  const answer = (act) => act.catch(say);

  // -- keys ------------------------------------------------------------------------------------

  function onkey(event, id) {
    if (event.key === 'Escape' && adding) {
      adder.leave();
      return true;
    }
    if (event.key === 'Escape' && (picked || wall.state.sel)) {
      wall.pick(null);
      return true;
    }
    if (event.ctrlKey || event.metaKey || event.altKey) return false;
    if (event.key === '+') {
      if (onWall(id)) askBeside('under', id);
      else askUnit();
      return true;
    }
    if (!id || !event.target.closest('[data-card]')) return false;
    if (words.has(id)) {
      if (event.key !== 'Delete' && event.key !== 'Backspace') return false;
      void noting.drop(id).catch(say);
      return true;
    }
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
    const notes = drawing.notes.filter(({ id }) => words.get(id)).map(({ id, x, y, w, h }) => ({ id, kind: 'note', name: '', text: words.get(id), x, y, w, h }));
    return {
      box: drawing.box,
      zones: drawing.zones.map(({ id, x, y, w, h }) => ({ id, x, y, w, h, title: id === LOOSE ? 'Under no command' : nameOf(id), under: sumOf(id === LOOSE ? null : all.get(id)), side: spec.orbat.sides[id] ?? null, tint: null })),
      cards: [...cards, ...notes],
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
  /** What the bar puts on the wall. */
  const MAKES = $derived([
    { id: 'force', label: 'Force', icon: 'flag', title: 'A block of its own: an army, a militia, a company', on: adding?.where === 'force' && !adding.list, drops: true, run: () => ask('force') },
    { id: 'unit', label: 'Unit', icon: 'shield', title: 'Under the force or the unit picked. Drag it onto the wall to say where (+)', on: Boolean(adding) && adding.where !== 'force' && !adding.list, drops: true, run: askUnit },
    { id: 'note', label: 'Note', icon: 'note', title: 'On the card picked, or on its own. Only on this wall', apart: true, drops: true, run: () => note(onWall(picked) ? picked : null) },
    { id: 'list', label: 'Paste a list', icon: 'stack', title: 'Several units at once', on: Boolean(adding?.list), run: () => askList() },
  ]);
  /** Where a new one from the bar would go, lit on the wall and said at the pointer. */
  function aimNew(what, x, y) {
    landing = null;
    if (!what) return null;
    const parent = what === 'force' ? null : underPoint(x, y);
    landing = { what, kind: parent ? 'under' : what === 'unit' ? 'loose' : what, parent, line: null };
    if (what === 'force') return 'A force of its own';
    if (what === 'note') return parent ? `About ${nameOf(parent)}` : 'On its own';
    return parent ? `Under ${nameOf(parent)}` : 'Under no command';
  }
  function putNew(what, x, y) {
    const parent = what === 'force' ? null : underPoint(x, y);
    if (what === 'note') note(parent);
    else ask(what === 'force' ? 'force' : parent ? 'under' : 'loose', parent, { beside: rectAt(x, y) });
  }
  untrack(() => oncanvas({
    reveal, add: bring, create,
    /** Units pasted in the bar as a list (`linesIn`'s lines), each filed under its own. */
    list: async (lines) => {
      const here = wall.mark();
      const known = await heldLines(wall, lines);
      if (here()) await bringIn(await addLines(wall, lines, known));
    },
    fit: (ids = null) => sheet?.fit(ids),
    zoom: (factor) => sheet?.zoom(factor),
    visible: () => sheet?.camera.visible(),
    drawing: draw,
    takes: ['organization'],
    levels: true,
    get makes() { return MAKES; },
    get whom() { return !adding && onWall(picked) ? `Under ${nameOf(picked)}` : ''; },
    aim: aimNew,
    put: putNew,
    get tools() { return bare ? [] : TOOLS; },
  }));
</script>

{#snippet zone(box)}
  {@const node = forest.nodes.get(box.of)}
  {#if box.loose}
    <ZoneHead loose {show} foot={box.foot} aimed={aim?.kind === 'loose'} onadd={() => ask('loose', null, { beside: sheet?.placeOf(box.id) })} />
  {:else if node}
    <ZoneHead card={infos.get(node.id)} all={all.get(node.id)} side={spec.orbat.sides[node.id] ?? null} foot={box.foot} w={box.w} picked={picked === node.id} {show}
      aimed={aimed(node.id)} faded={held?.id === node.id} onpress={(event) => takeForce(event, box)}
      onpick={() => { if (!carry.slid) press(node.id); }} onside={(side) => setSide(wall, node.id, side)} onadd={() => askBeside('under', node.id)} onmenu={(event) => openMenu(event, node.id)}
      oncrest={(event) => crest.ask(node.id, pointOf(event), event.currentTarget)} />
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
  {#if box.note}
    <WallNote text={words.get(box.id) ?? ''} writing={noting.writing === box.id} {active} faded={held?.id === box.id} onpress={(event) => takeNote(event, box)} onmenu={(event) => noteMenu(event, box)}
      onwrite={() => { if (!carry.slid) noting.write(box.id); }} ondone={(text) => noting.done(box.id, text).catch(say)} ondelete={() => noting.drop(box.id).catch(say)} />
  {:else if node}
    {@const info = infos.get(box.id)}
    <UnitCard card={info} big={box.big} short={box.h < CARD.small} side={sideFor(box.id)} all={all.get(box.id)} folded={isFolded(box.id)} holds={node.units.length > 0} picked={picked === box.id} {active}
      site={sites && (box.big || sites.has(box.id)) && !info.gone ? info.base?.label ?? '' : null} {show} waiting={info.waiting} doubts={info.disputed.length ? disputes(facts, box.id, wall.day) : []}
      faded={held?.id === box.id} aimed={aimed(box.id)}
      onpress={(event) => take(event, box)} oncard={() => { if (!carry.slid) press(box.id); }} onmenu={(event) => openMenu(event, box.id)}
      onfold={() => fold(box.id, !isFolded(box.id))} onadd={(where) => askBeside(where, box.id)}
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
    {@const at = drawing.spare}
    <button type="button" class="spare" class:aimed={aim?.kind === 'force'} style:left="{at.x}px" style:top="{at.y}px" style:width="{at.w}px" style:height="{at.h}px" onclick={() => ask('force')}>
      {#if held?.what === 'unit'}A force of its own{:else}<Icon name="plus" size={14} />New force{/if}
    </button>
    {#if offered && waits}<div class="spare" class:aimed={aim?.kind === 'loose'} style:left="{waits.x}px" style:top="{waits.y}px" style:width="{waits.w}px" style:height="{waits.h}px">Under no command</div>{/if}
  {/if}
  {#if held && (held.what === 'note' || infos.has(held.id))}
    <div class="held" style:left="{held.x - held.dx}px" style:top="{held.y - held.dy}px" style:width="{held.box.w}px" style:height="{held.box.h}px">
      {#if held.what === 'note'}<WallNote text={words.get(held.id) ?? ''} />
      {:else}<UnitCard card={infos.get(held.id)} big={held.box.big} short={held.box.h < CARD.small} side={sideFor(held.id)} all={all.get(held.id)} {show} />{/if}
    </div>
    <span class="says" class:nowhere={!held.drop} style:left="{held.x}px" style:top="{held.y}px" style:transform="scale({1 / (sheet?.camera.k ?? 1)}) translate(14px, 18px)" role="status">{aimWords}</span>
  {/if}
{/snippet}

<TreeCanvas bind:this={sheet} {wall} part="orbat" label="Order of battle" {boxes} {lines} busy={Boolean(held)} panel={Boolean(adding && !adding.beside)} {whole} {first} {start} {lit} {zone} {card} {line} {over} {onkey} onground={() => wall.pick(null)}
  ondblclick={groundTwice} oncontextmenu={groundMenu} ondragover={dragover} ondragleave={() => (wearing = null)} ondrop={drop}>
  {#if bare && !adding && !noting.writing}
    <EmptyWall title="Which force is this about?" words="A force is a block. Its units go inside, one under the other." starts={[
      { id: 'force', label: 'Create a force', icon: 'plus', run: () => ask('force') }, { id: 'list', label: 'Paste a list', icon: 'stack', run: () => askList() },
    ]} />
  {/if}
</TreeCanvas>

<Crest bind:this={crest} {wall} />
<ContextMenu {menu} onclose={() => (menu = null)} />

{#if adding}
  <AddUnit bind:this={adder} bind:name={typed} {wall} {forest} where={adding.where} by={adding.by} beside={adding.beside} list={adding.list} side={adding.by ? sideFor(adding.by) : null} pressable={!bare}
    exclude={adding.by ? [adding.by, ...above(forest, adding.by), ...(adding.where === 'over' ? under(adding.by) : [])] : []}
    here={() => [...forest.nodes.keys()]} onshow={reveal} onadded={added} onfree={() => (adding = { ...adding, where: adding.list ? 'force' : 'loose', by: null })} onclose={() => shut(adding?.by)} />
{/if}
{#if choosing}
  <PickOne caseId={wall.state.caseId} anchor={choosing.anchor} types={['organization']} exclude={[choosing.id, commandOf(choosing.id)?.id, ...under(choosing.id)].filter(Boolean)} label="Move {nameOf(choosing.id)} under" make={[]}
    onpick={(to) => land(choosing.id, { kind: 'under', parent: to.id, line: null }, choosing.at)} onclose={() => (choosing = null)} />
{/if}
{#if moving}
  <FloatingMenu at={moving.at} width={290} role="dialog" label="Since when" stays={dated} onclose={() => shut(moving?.id)}>
    <MoveUnit {wall} unit={nameOf(moving.id)} dated={facts.said.has(`part-of ${moving.id}`)} later={Boolean(moving.later)} bind:dirty={dated}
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
  .spare {
    position: absolute;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    border: 1px dashed var(--border-strong);
    border-radius: 8px;
    background: color-mix(in srgb, var(--bg-0) 70%, transparent);
    color: var(--text-2);
    font-size: 13px;
    white-space: nowrap;
  }
  button.spare { cursor: pointer; }
  button.spare:hover { border-color: var(--text-2); color: var(--text-1); }
  :global(.far) .spare { font-size: 20px; }
  .spare.aimed { border: 2px solid var(--accent); background: var(--accent-soft); color: var(--text-1); }
  .proposal { display: flex; align-items: center; gap: 6px; padding: 5px 6px; font-size: var(--fs-sm); }
  .proposal span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
</style>
