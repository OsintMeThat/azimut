<script>
  /**
   * The family tree: couples side by side, their children under them, on the day the wall is read.
   *
   * The tree is the case's own: whoever is tied by a parent, a child or a partner to the people
   * it starts from. Its shape holds through the years, so that turning the days only brings
   * people in where their place was kept. What the case does not say is left open rather than
   * filled in: a parent nobody knows is a "?", a brother or a sister known by the words of a tie
   * alone stands under parents unknown.
   *
   * Somebody new is added from the bar, from a card or from the ground by the box that creates
   * (`make/MakeBox`); one dragged onto another is tied to them.
   */
  import { tick, untrack } from 'svelte';
  import ContextMenu from '../../components/ContextMenu.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import { toast } from '../../lib/state.svelte.js';
  import { around } from '../../lib/wall/camera.svelte.js';
  import { createCarry } from '../../lib/wall/carry.svelte.js';
  import { dayText } from '../../lib/wall/cardFacts.js';
  import { placesAt } from '../../lib/wall/day.js';
  import { familyAt, kinOffers, planFamily, readKin } from '../../lib/wall/family.js';
  import { addFamily, addKin, leaveFamily } from '../../lib/wall/familyActs.js';
  import { kinAt, mayTie } from '../../lib/wall/familyDrop.js';
  import { DRAFT, createNoting } from '../../lib/wall/noting.svelte.js';
  import { addPeople, heldLines } from '../../lib/wall/orbatLines.js';
  import { readFamily, yearsOf } from '../../lib/wall/familyTree.js';
  import { dropProposal, keepProposal, setFold, setFolds } from '../../lib/wall/orbatActs.js';
  import { above, foldOrder, roomOf } from '../../lib/wall/orbatFold.js';
  import { pathOf } from '../../lib/wall/orbatLayout.js';
  import { freeSpot, sizeOf } from '../../lib/wall/peopleCards.js';
  import { familyShown, kinOf } from '../../lib/wall/seeds.js';
  import KinCard from './family/KinCard.svelte';
  import EmptyWall from './make/EmptyWall.svelte';
  import MakeBox from './make/MakeBox.svelte';
  import MakePanel from './make/MakePanel.svelte';
  import Target from './make/Target.svelte';
  import WallNote from './make/WallNote.svelte';
  import DeleteOne from './orbat/DeleteOne.svelte';
  import TreeCanvas from './orbat/TreeCanvas.svelte';

  let { wall, oncanvas = () => {} } = $props();

  let sheet = $state.raw(null);
  const noting = createNoting(untrack(() => wall), 'family');
  const say = (error) => toast(error.message, 'danger');

  // -- what is drawn -------------------------------------------------------------------------

  const facts = $derived(wall.facts);
  /** The people it starts from: those the wall was given, else those of its cards who are kin. */
  const spec = $derived.by(() => {
    const { family, people } = wall.state.spec;
    return { family: $state.snapshot(familyShown(facts, { family, people })) };
  });
  const level = $derived(wall.state.spec.show.level ?? 'usual');
  const show = $derived({ years: level !== 'less', homes: level === 'all' });
  /** What ended is drawn faint, with its years, unless the wall leaves it out. */
  const past = $derived(wall.state.spec.show.past !== false);

  let opened = $state.raw(new Set());
  const room = $derived(roomOf(sheet?.camera));
  const kin = $derived(readKin(facts, spec.family.roots));
  const plan = $derived(planFamily({ kin, spec, opened, room }));
  const at = $derived(familyAt(plan, wall.day));
  const over = $derived(new Set(at.couples.filter((union) => union.over).map((union) => union.id)));
  const lines = $derived(past ? at.lines : at.lines.filter((line) => line.kind !== 'couple' || !over.has(line.union)));
  const offers = $derived(kinOffers(facts));
  const bare = $derived(!spec.family.roots.some((id) => facts.scene.entities[id]));
  const ghosts = $derived(new Map(at.couples.filter((union) => union.ghost).map((union) => [union.a, union])));

  /** The notes about somebody drawn that day, by them; the others where they were put. */
  const NOTE = 190;
  const noteSize = (text) => sizeOf({ kind: 'note', text, w: NOTE });
  const notes = $derived(noting.list(wall.state.spec.family.notes ?? [], facts.scene.entities).flatMap((note) => {
    const by = note.on ? plan.cards.get(note.on) : { x: 0, y: 0 };
    return by && (!note.on || at.here.has(note.on)) ? [{ ...note, x: by.x + note.x, y: by.y + note.y, ...noteSize(note.text) }] : [];
  }));
  const whole = $derived(around([...(plan.box ? [plan.box] : []), ...notes]));

  const LABEL = { w: 88, h: 17 };
  const boxes = $derived([
    ...[...at.here].map((id) => ({ ...plan.cards.get(id), aside: ghosts.has(id) })),
    ...at.couples.filter((union) => union.points && show.years && (past || !union.over) && wordsOf(union)).map((union) => {
      const [[left, y], [right]] = [union.points[union.points.length === 2 ? 0 : 1], union.points[union.points.length === 2 ? 1 : 2]];
      return { id: `label ${union.id}`, aside: true, union, x: (left + right) / 2 - LABEL.w / 2, y: y - LABEL.h - 2, ...LABEL };
    }),
    ...at.couples.filter((union) => union.unknown && !union.ghost && union.kids.length).map((union) => ({ id: `other ${union.id}`, aside: true, other: union, x: union.unknown.x - 9, y: union.unknown.y - 7, w: 18, h: 18 })),
    ...notes.map((note) => ({ ...note, note: true, over: note.id === noting.writing })),
  ]);
  const year = (day) => new Date(day * 86400000).getUTCFullYear();
  /** "2009", "2009 to 2018", "to 2018". */
  function wordsOf({ since, until, over: ended }) {
    if (ended) return since === null ? `to ${year(until)}` : `${year(since)} to ${year(until)}`;
    return since === null ? '' : `${year(since)}`;
  }

  const picked = $derived(wall.state.sel?.kind === 'entity' ? wall.state.sel.id : null);
  const tieOf = (row) => (row?.statement ? ['statement', row.statement] : row?.link ? ['link', row.link] : null);
  const isPicked = (tie) => Boolean(tie && wall.state.sel?.kind === tie[0] && wall.state.sel.id === tie[1]);
  const nameOf = (id) => wall.nameOf(id) || facts.scene.entities[id]?.label || '';
  /** The parents each is drawn under: of two said to be the same one, one alone. Words like "brother of" name none. */
  const bornTo = $derived(new Map(kin.unions.flatMap(({ a, b, kids }) => kids.filter((kid) => !kid.beside).map((kid) => [kid.id, [a, b].filter(Boolean)]))));
  const hasBoth = (id) => bornTo.get(id)?.length === 2;
  const isFolded = (id) => plan.folded.has(id);
  const holds = (id) => (kin.tree.nodes.get(id)?.units.length ?? 0) > 0;
  const homeOf = (id) => {
    const target = placesAt(facts, id, wall.day).find((place) => place.value === 'home' || place.value === null)?.target;
    return target ? facts.scene.entities[target]?.label ?? '' : '';
  };
  /** What is argued about whose child somebody is, in words. */
  function doubtOf(id) {
    const rows = kin.parents.get(id) ?? [];
    const others = kin.others.filter((row) => row.child === id).map((row) => nameOf(row.parent));
    if (others.length) return `Also said to be the child of ${others.join(' or ')}`;
    const rivals = rows.flatMap((row) => row.rivals).filter((rival) => rival.subject && rival.subject !== id).map((rival) => nameOf(rival.subject)).filter(Boolean);
    if (rivals.length) return `Also said to be the child of ${[...new Set(rivals)].join(' or ')}`;
    return rows.some((row) => row.disputed) ? 'Whose child this is, is disputed' : '';
  }
  const confidenceOf = (line) => (line.kind === 'couple' ? plan.unions.find((union) => union.id === line.union)?.tie : line)?.confidence ?? 0;
  const lineTie = (line) => tieOf(line.kind === 'couple' ? plan.unions.find((union) => union.id === line.union)?.tie : line);
  function lineSays(line) {
    if (line.kind === 'other') return `${nameOf(line.parent)} is also said to be a parent of ${nameOf(line.child)}`;
    if (line.beside) return `Said to be a brother or a sister of ${nameOf(line.beside)}. No parent of theirs is stated`;
    return null;
  }

  // -- folds ---------------------------------------------------------------------------------

  const foldable = $derived(foldOrder(kin.tree, kin.known));
  function fold(id, folded) {
    opened = new Set([...opened].filter((each) => each !== id));
    void setFold(wall, id, folded, 'family');
  }
  async function foldAll(folded) {
    opened = new Set();
    await setFolds(wall, foldable, folded, 'family');
    await tick();
    sheet?.fit();
  }

  // -- adding ----------------------------------------------------------------------------------

  /**
   * `{ rel, by, of: [id], mates, mate, beside, list }`: who somebody is added to, and for a child
   * with whom; `rel` null for somebody of another family. `beside` is what it was asked from, null
   * when it is docked.
   */
  let adding = $state.raw(null);
  let maker = $state();
  /** What is typed in its field. */
  let typed = $state('');
  const RELS = { parent: 'Parent', partner: 'Partner', child: 'Child', sibling: 'Brother or sister' };
  const tiedTo = ({ rel, of }) => `${RELS[rel]} of ${nameOf(of)}`;
  const pointOf = (event) => {
    const box = event.currentTarget?.getBoundingClientRect?.();
    return event.clientX || !box ? { x: event.clientX, y: event.clientY + 8 } : { x: box.left + box.width / 2, y: box.bottom + 6 };
  };
  const rectAt = (x, y) => ({ left: x, right: x, top: y - 40 });
  const inTree = (id) => Boolean(id && kin.people.has(id));
  /** What the box asks about somebody, `of` the brothers and sisters a parent is of. */
  function kinTo(rel, by, of = [by]) {
    if (rel === 'child') {
      const mates = at.couples.filter((union) => union.b && (union.a === by || union.b === by)).map((union) => ({ id: union.a === by ? union.b : union.a, over: union.over }));
      return { rel, by, of, mates, mate: (mates.find((one) => !one.over) ?? null)?.id ?? null };
    }
    if (rel === 'sibling' && bornTo.has(by)) return { rel, by, of: bornTo.get(by), asChild: true };
    return { rel, by, of };
  }
  function ask(rel, by, { of, beside = null } = {}) {
    if (!adding) typed = '';
    adding = { ...kinTo(rel, by, of), beside };
    if (picked) wall.pick(null);
  }
  const askBeside = (rel, by, of) => ask(rel, by, { of, beside: sheet?.placeOf(by) });
  function askNew({ beside = null, list = false } = {}) {
    if (!adding) typed = '';
    adding = { rel: null, by: null, of: [], beside, list };
  }
  /** A name found nowhere: it is in the field of the box that creates, for whoever it was open on. */
  function create(name) {
    if (!adding || adding.list) askNew();
    typed = name;
  }
  /** While the box is open, whoever is pressed is who the next one is of. */
  function press(id) {
    if (!adding?.rel) return void wall.pick('entity', id);
    if (adding.rel === 'parent' && hasBoth(id)) return void toast(`${nameOf(id)} has two parents already.`);
    adding = { ...kinTo(adding.rel, id), beside: adding.beside };
    maker?.ready();
    return undefined;
  }
  // who it was about left the tree, by Undo
  $effect(() => {
    if (adding?.by && !kin.people.has(adding.by)) untrack(() => askNew());
  });
  /** A name goes to who the box was about when it was entered, whoever it is about by its turn. */
  const add = $derived.by(() => {
    const to = adding;
    return (person) => put(person, to);
  });
  async function put(person, { rel, of, mate, asChild, by }) {
    if (!rel) {
      const id = await addFamily(wall, person);
      await tick();
      await reveal(id);
      // the next one is a relative of theirs, from their card or the bar
      if (!maker?.busy()) wall.pick('entity', id);
      return 'last';
    }
    const known = (kid) => kin.parents.get(kid)?.some((row) => row.id === person.id);
    if (rel === 'parent' && of.some((kid) => hasBoth(kid) && !known(kid))) throw new Error(`${nameOf(by)} has two parents already.`);
    const id = await addKin(wall, person, { rel: asChild ? 'child' : rel, of: rel === 'child' && mate ? [...of, mate] : of });
    opened = new Set([...opened, by, ...above(kin.tree, by)]);
    await tick();
    sheet?.follow([id]);
    light(id);
    return rel === 'parent' && (of.length > 1 || hasBoth(by)) ? 'last' : true;
  }
  /** People pasted as a list (`linesIn`'s lines), each a child of the one it stands under. */
  const lists = {
    held: (lines) => heldLines(wall, lines, { type: 'person' }),
    add: async (lines, held, onstep) => {
      const ids = await addPeople(wall, lines, held, { onstep });
      await tick();
      sheet?.open(ids);
    },
  };
  function shut() {
    const id = adding?.by;
    adding = null;
    sheet?.regain(id);
  }

  // -- moving --------------------------------------------------------------------------------------

  const carry = createCarry({ camera: () => sheet.camera, hold: () => wall.hold(), whole: () => whole });
  const held = $derived(carry.held);
  /** Where a new one from the bar would land. */
  let landing = $state.raw(null);
  const aim = $derived(held?.drop ?? landing ?? (adding?.by ? { of: adding.by } : null));
  const drawnCards = () => [...at.here].filter((id) => !ghosts.has(id)).map((id) => ({ id, ...plan.cards.get(id) }));
  /** Who is drawn under a point of the wall. */
  const personAt = (x, y) => drawnCards().find((card) => x >= card.x && x <= card.x + card.w && y >= card.y && y <= card.y + card.h)?.id ?? null;
  /** Where somebody in the hand, or a new one with null, would be tied. */
  function kinUnder(x, y, moving = null) {
    const to = kinAt(drawnCards(), x, y);
    if (!to || (to.rel === 'parent' && hasBoth(to.of))) return null;
    return moving && (!mayTie(kin, moving, to) || (to.rel === 'child' && hasBoth(moving))) ? null : to;
  }
  const take = (event, box) => carry.take(event, box, { what: 'person', aim: (x, y) => kinUnder(x, y, box.id), land: (to) => tie(box.id, to).catch(say) });
  async function tie(id, to) {
    await addKin(wall, { id, label: nameOf(id) }, { rel: to.rel, of: [to.of] });
    await tick();
    sheet?.follow([id]);
    toast(`${nameOf(id)} is now ${to.rel === 'partner' ? 'the partner' : `a ${to.rel}`} of ${nameOf(to.of)}.`, 'info', 8000, { label: 'Undo', onClick: wall.undoLast(`Added ${nameOf(id)}`) });
  }

  // -- notes -----------------------------------------------------------------------------------------

  /** Where a note stands: free ground by somebody, or by a point of the wall for one about nobody. */
  function placeBy(on, { point = null, text = '' } = {}) {
    const card = on ? plan.cards.get(on) : null;
    const size = noteSize(text);
    const from = card ? { x: card.x + card.w + 16 + size.w / 2, y: card.y + size.h / 2 } : point ?? { x: size.w / 2, y: (plan.box?.h ?? 0) + 40 + size.h / 2 };
    // clear of the cards, and of the lines between them
    const ways = lines.flatMap(({ points }) => points.slice(1).map(([bx, by], i) => ({ x: Math.min(bx, points[i][0]), y: Math.min(by, points[i][1]), w: Math.abs(bx - points[i][0]), h: Math.abs(by - points[i][1]) })));
    const spot = freeSpot(from, size, [...boxes.filter((box) => !box.union && !box.other), ...ways], 12);
    return { on, x: spot.x - (card?.x ?? 0), y: spot.y - (card?.y ?? 0) };
  }
  function note(on = null, point = null) {
    noting.start(placeBy(on, { point }));
    void tick().then(() => sheet?.reveal([DRAFT]));
  }
  /** A note is put where it is let go: on somebody it goes with them, elsewhere it stays about who it was. */
  const takeNote = (event, box) => carry.take(event, box, {
    what: 'note',
    aim: (x, y) => { const of = personAt(x, y); return { of: of === box.on ? null : of, x: x - (held?.dx ?? 0), y: y - (held?.dy ?? 0) }; },
    land: ({ of, x, y }) => {
      const by = box.on ? plan.cards.get(box.on) : { x: 0, y: 0 };
      void noting.move(box.id, of ? placeBy(of, { text: box.text }) : { on: box.on, x: Math.round(x - by.x), y: Math.round(y - by.y) }).catch(say);
    },
  });
  function noteMenu(event, box) {
    event.preventDefault();
    event.stopPropagation();
    menu = { at: pointOf(event), items: noting.items(box, { about: nameOf(box.on), free: { x: box.x, y: box.y } }) };
  }
  /** The line from who a note is about to it, across the ground between them. */
  function stringOf(box) {
    const card = plan.cards.get(box.on);
    const [ax, ay, bx, by] = [card.x + card.w / 2, card.y + card.h / 2, box.x + box.w / 2, box.y + box.h / 2];
    const [dx, dy] = [bx - ax, by - ay];
    const out = (one) => Math.min(1, Math.abs((one.w / 2 + 2) / (dx || 1e-6)), Math.abs((one.h / 2 + 2) / (dy || 1e-6)));
    const [from, to] = [out(card), 1 - out(box)];
    return from < to ? `M${ax + dx * from} ${ay + dy * from}L${ax + dx * to} ${ay + dy * to}` : '';
  }

  // -- menus -----------------------------------------------------------------------------------

  let menu = $state.raw(null);
  let answering = $state.raw(null);
  /** `{ id, name }`: somebody to delete from the case, once asked. */
  let deleting = $state.raw(null);

  function openMenu(event, id) {
    event.preventDefault();
    event.stopPropagation();
    const where = pointOf(event);
    const own = readFamily(facts, [id]).people;
    const others = spec.family.roots.filter((root) => !own.has(root));
    menu = {
      at: where, title: nameOf(id),
      items: [
        { label: 'Change it', icon: 'edit', run: () => wall.pick('entity', id) },
        { label: 'Add a note', icon: 'note', title: 'Only on this wall', run: () => note(id) },
        'sep',
        !hasBoth(id) && { label: 'Add a parent', icon: 'plus', run: () => askBeside('parent', id) },
        { label: 'Add a partner', icon: 'plus', run: () => askBeside('partner', id) },
        { label: 'Add a child', icon: 'plus', keys: '+', run: () => askBeside('child', id) },
        { label: 'Add a brother or sister', icon: 'plus', run: () => askBeside('sibling', id) },
        holds(id) && 'sep',
        holds(id) && { label: isFolded(id) ? 'Unfold their children' : 'Fold their children', icon: isFolded(id) ? 'chevronDown' : 'chevronUp', keys: 'Space', run: () => fold(id, !isFolded(id)) },
        'sep',
        // the last family would come back by itself from the cards of the wall
        (others.length > 0 || !kinOf(facts, wall.state.spec).length) && { label: 'Take off this wall', icon: 'eyeOff', title: 'With their family. The case keeps them', run: () => { wall.pick(null); void leaveFamily(wall, id, own); } },
        { label: 'Delete from the case', icon: 'trash', danger: true, run: () => (deleting = { id, name: nameOf(id) }) },
      ].filter(Boolean),
    };
  }
  const answer = (act) => act.catch(say);
  function groundMenu(event) {
    event.preventDefault();
    const { clientX: x, clientY: y } = event;
    menu = { at: { x, y }, items: [
      { label: 'New person', icon: 'user', run: () => askNew({ beside: rectAt(x, y) }) },
      { label: 'New note', icon: 'note', run: () => note(null, sheet.camera.toWorld(x, y)) },
      { label: 'Paste a list', icon: 'stack', run: () => askNew({ list: true }) },
      ...(bare ? [] : ['sep', { label: 'See the whole wall', icon: 'maximize', keys: '0', run: () => sheet?.fit() }]),
    ] };
  }
  function groundTwice(event) {
    if (!event.target.closest('button, input, textarea, [data-box]')) askNew({ beside: rectAt(event.clientX, event.clientY) });
  }

  function onkey(event, id) {
    if (event.key === 'Escape' && adding) {
      maker?.close();
      return true;
    }
    if (event.key === 'Escape' && wall.state.sel) {
      wall.pick(null);
      return true;
    }
    if (event.ctrlKey || event.metaKey || event.altKey) return false;
    if (event.key === '+') {
      const by = [id, picked].find(inTree);
      if (by) askBeside('child', by);
      else askNew();
      return true;
    }
    if (!id || !event.target.closest('[data-card]')) return false;
    if (notes.some((one) => one.id === id)) {
      if (event.key !== 'Delete' && event.key !== 'Backspace') return false;
      void noting.drop(id).catch(say);
      return true;
    }
    if (event.key !== ' ') return false;
    if (holds(id)) fold(id, !isFolded(id));
    return true;
  }

  // -- what the bar and the other panels ask of it -----------------------------------------------

  let lit = $state.raw(new Map());
  let stamp = 0;
  const light = (id) => { lit = new Map([[id, ++stamp]]); };
  /** The person a fact is about: a child for a parent, the first of a couple. */
  function personOf(what) {
    if (kin.people.has(what)) return what;
    const row = facts.claims.get(what) ?? facts.scene.links.find((link) => link.id === what);
    if (!row) return null;
    const [one, other] = [row.about ?? row.from, row.joins ?? row.to];
    return (row.states ?? row.type) === 'parent-of' && kin.people.has(other) ? other : kin.people.has(one) ? one : kin.people.has(other) ? other : null;
  }
  async function reveal(what) {
    const id = personOf(what);
    if (!id) return false;
    const { from } = plan.spans.get(id) ?? {};
    if (from !== null && from > wall.day) {
      wall.setDay(from);
      toast(`${nameOf(id)} was not born yet on the day you were reading. The wall is now read on ${dayText(from)}.`);
    }
    const shut = above(kin.tree, id).filter(isFolded);
    if (shut.length) opened = new Set([...opened, ...shut]);
    await tick();
    sheet?.reveal([id]);
    light(id);
    return true;
  }
  /** Somebody found in the bar: shown where they stand, or put on the wall with their family. `on` is the wall as an act of several steps is given it. */
  async function bring(id, { on = wall } = {}) {
    const here = wall.mark();
    if (!(await reveal(id))) {
      if (!here()) return;
      await addFamily(on, { id, label: wall.nameOf(id) || 'somebody' });
      await tick();
      await reveal(id);
    }
    wall.pick('entity', id);
  }

  function draw() {
    const cards = boxes.filter((box) => !box.union && !box.other && (!box.note || box.text)).map(({ id, x, y, w, h, note: written, text }) => {
      if (written) return { id, kind: 'note', name: '', text, x, y, w, h };
      if (ghosts.has(id)) return { id, kind: 'ghost', name: 'Parents unknown', under: '', x, y, w, h, folded: null };
      const dates = yearsOf(facts.scene.entities[id], wall.day);
      const hidden = plan.inside.get(id);
      return { id, kind: 'person', name: nameOf(id), under: show.years ? dates : '', dates, x, y, w, h, folded: hidden ? { count: hidden.units, lost: 0, news: hidden.news || hidden.disputed } : null };
    });
    return {
      box: whole, zones: [], cards,
      edges: lines.map((line) => {
        const union = plan.unions.find((each) => each.id === line.union);
        const [lx, ly] = [(line.points[0][0] + line.points.at(-1)[0]) / 2, line.points[0][1]];
        return {
          id: line.id, kind: line.kind === 'couple' ? 'couple' : 'rank', path: pathOf(line.points), from: line.from, to: line.to,
          label: line.kind === 'couple' && show.years ? wordsOf({ ...union, over: over.has(line.union) }) : '', lx, ly,
          confidence: confidenceOf(line), waiting: false, disputed: Boolean(line.disputed), past: over.has(line.union) && line.kind === 'couple', side: null,
        };
      }),
    };
  }

  const TOOLS = $derived([
    { id: 'unfold', icon: 'chevronDown', title: 'Unfold all', words: 'Unfold all', disabled: !plan.folded.size, run: () => foldAll(false) },
    { id: 'fold', icon: 'chevronUp', title: 'Fold all', words: 'Fold all', disabled: !foldable.some((id) => !plan.folded.has(id)), run: () => foldAll(true) },
  ]);
  /** What the bar adds: relatives of the one picked, or of whom the box is about; else somebody new. */
  const about = $derived([adding ? adding.by : picked].find(inTree) ?? null);
  const MAKES = $derived([
    ...(about ? Object.entries(RELS).map(([rel, label]) => {
      const full = rel === 'parent' && hasBoth(about);
      return { id: rel, label, icon: 'user', title: full ? 'Both parents are there' : tiedTo({ rel, of: about }), disabled: full, on: adding?.rel === rel, run: () => ask(rel, about, { beside: adding?.beside }) };
    }) : [{ id: 'person', label: 'Person', icon: 'user', title: 'Somebody new in the tree. Drag it onto somebody to tie them (+)', on: Boolean(adding && !adding.list), drops: true, run: () => askNew() }]),
    { id: 'note', label: 'Note', icon: 'note', title: about ? `About ${nameOf(about)}. Only on this wall` : 'Only on this wall', apart: true, drops: true, run: () => note(about) },
    ...(about ? [] : [{ id: 'list', label: 'Paste a list', icon: 'stack', title: 'Several people at once', on: Boolean(adding?.list), run: () => askNew({ list: true }) }]),
  ]);
  /** Where a new one from the bar would go, lit on the wall and said at the pointer. */
  function aimNew(what, clientX, clientY) {
    landing = null;
    if (!what) return null;
    const { x, y } = sheet.camera.toWorld(clientX, clientY);
    landing = what === 'note' ? { of: personAt(x, y) } : kinUnder(x, y);
    if (what === 'note') return landing.of ? `About ${nameOf(landing.of)}` : 'On its own';
    return landing ? tiedTo(landing) : 'Somebody new';
  }
  function putNew(what, clientX, clientY) {
    const point = sheet.camera.toWorld(clientX, clientY);
    if (what === 'note') return note(personAt(point.x, point.y), point);
    const to = kinUnder(point.x, point.y);
    return to ? askBeside(to.rel, to.of) : askNew({ beside: rectAt(clientX, clientY) });
  }
  untrack(() => oncanvas({
    reveal, add: bring, create,
    /** People pasted in the bar as a list (`linesIn`'s lines). */
    list: async (lines) => {
      const here = wall.mark();
      const known = await lists.held(lines);
      if (here()) await lists.add(lines, known);
    },
    fit: (ids = null) => sheet?.fit(ids),
    zoom: (factor) => sheet?.zoom(factor),
    visible: () => sheet?.camera.visible(),
    drawing: draw,
    takes: ['person'],
    levels: true,
    past: true,
    get makes() { return MAKES; },
    get whom() { return about ? `For ${nameOf(about)}` : ''; },
    aim: aimNew,
    put: putNew,
    get tools() { return bare ? [] : TOOLS; },
  }));
</script>

{#snippet line(way, drawn)}
  {@const tie = lineTie(way)}
  {@const says = lineSays(way)}
  <path class="tie {way.kind} c{way.beside ? 0 : confidenceOf(way)}" class:words={way.beside} class:past={way.kind === 'couple' && over.has(way.union)} class:disputed={way.disputed} class:picked={isPicked(tie)} use:drawn={way} />
  <path class="hit" class:pressed={tie} role="presentation" use:drawn={way} onclick={() => tie && wall.pick(...tie)}>{#if says}<title>{says}</title>{/if}</path>
{/snippet}

{#snippet card(box, active)}
  {#if box.union}
    <button type="button" class="years" class:past={box.union.over} tabindex="-1" title={box.union.over ? 'They are no longer together' : 'Together since'} onclick={() => { const tie = tieOf(box.union.tie); if (tie) wall.pick(...tie); }}>{wordsOf(box.union)}</button>
  {:else if box.other}
    <button type="button" class="unknown" tabindex="-1" title="Nobody knows the other parent. Add them" aria-label="Add the other parent of {box.other.kids.map((kid) => nameOf(kid.id)).join(', ')}"
      onclick={() => askBeside('parent', box.other.kids[0].id, box.other.kids.map((kid) => kid.id))}>?</button>
  {:else if box.aside}
    {@const kids = ghosts.get(box.id)?.kids ?? []}
    <button type="button" class="nobody" tabindex="-1" title="Known as brothers and sisters. Add a parent of theirs" onclick={() => askBeside('parent', kids[0].id, kids.map((kid) => kid.id))}>Parents unknown</button>
  {:else if box.note}
    <WallNote text={box.text} writing={noting.writing === box.id} {active} faded={held?.id === box.id} onpress={(event) => takeNote(event, box)} onmenu={(event) => noteMenu(event, box)}
      onwrite={() => { if (!carry.slid) noting.write(box.id); }} ondone={(text) => noting.done(box.id, text).catch(say)} ondelete={() => noting.drop(box.id).catch(say)} />
  {:else if facts.scene.entities[box.id]}
    <KinCard entity={facts.scene.entities[box.id]} name={nameOf(box.id)} years={yearsOf(facts.scene.entities[box.id], wall.day)} home={show.homes ? homeOf(box.id) : ''} late={at.late.has(box.id)}
      picked={picked === box.id} {active} {show} doubt={doubtOf(box.id)} full={hasBoth(box.id)} holds={holds(box.id)} folded={isFolded(box.id)} inside={plan.inside.get(box.id)}
      waiting={offers.get(box.id) ?? []} aimed={aim?.of === box.id && !aim.line} faded={held?.id === box.id} onpress={(event) => take(event, box)}
      oncard={() => { if (!carry.slid) press(box.id); }} onmenu={(event) => openMenu(event, box.id)} onadd={(rel) => askBeside(rel, box.id)}
      onfold={() => fold(box.id, !isFolded(box.id))} onwaiting={(event) => (answering = { id: box.id, anchor: event.currentTarget })} />
  {/if}
{/snippet}

{#snippet hand()}
  <svg class="strings" width="1" height="1" aria-hidden="true">{#each notes.filter((one) => one.on) as one (one.id)}<path d={stringOf(one)} />{/each}</svg>
  {#if aim?.line}<span class="slot" style:left="{aim.line.x}px" style:top="{aim.line.y}px" style:width="{aim.line.w}px" style:height="{aim.line.h}px"></span>{/if}
  {#if held}
    <div class="held" style:left="{held.x - held.dx}px" style:top="{held.y - held.dy}px" style:width="{held.box.w}px" style:height="{held.box.h}px">
      {#if held.what === 'note'}<WallNote text={held.box.text} />
      {:else if facts.scene.entities[held.id]}<KinCard entity={facts.scene.entities[held.id]} name={nameOf(held.id)} {show} />{/if}
    </div>
    {#if held.what === 'person' || held.drop?.of}
      <span class="says" class:nowhere={!held.drop} style:left="{held.x}px" style:top="{held.y}px" style:transform="scale({1 / (sheet?.camera.k ?? 1)}) translate(14px, 18px)" role="status">{!held.drop ? 'Drop them on a relative of theirs' : held.what === 'note' ? `About ${nameOf(held.drop.of)}` : tiedTo(held.drop)}</span>
    {/if}
  {/if}
{/snippet}

<TreeCanvas bind:this={sheet} {wall} part="family" label="Family tree" out={84} {boxes} {lines} busy={Boolean(held)} panel={Boolean(adding && !adding.beside)} whole={room ? whole : null} first={spec.family.roots[0] ?? null} {lit} {card} {line} over={hand} {onkey} onground={() => wall.pick(null)}
  ondblclick={groundTwice} oncontextmenu={groundMenu}>
  {#if bare && !adding && !notes.length}
    <EmptyWall title="Whose family is this?" words="Start with one person, then add their parents, partner and children." starts={[
      { id: 'person', label: 'Create a person', icon: 'plus', run: () => askNew() }, { id: 'list', label: 'Paste a list', icon: 'stack', run: () => askNew({ list: true }) },
    ]} />
  {/if}
</TreeCanvas>

<ContextMenu {menu} onclose={() => (menu = null)} />

{#if adding}
  {@const title = adding.rel ? `New ${RELS[adding.rel].toLowerCase()}` : 'New person'}
  <MakePanel beside={adding.beside} label={title} onclose={() => maker?.close()}>
    <MakeBox bind:this={maker} bind:name={typed} caseId={wall.state.caseId} kind="person" dated unnamed {title} exclude={[adding.by, ...adding.of].filter(Boolean)} fresh={[wall.state.scene, wall.state.redos]}
      here={() => [...kin.people]} onshow={reveal} lists={adding.rel ? null : lists} list={adding.list} onadd={add} onclose={shut}>
      {#if adding.rel}
        <Target how="{RELS[adding.rel]} of" entity={facts.scene.entities[adding.by]} name={(adding.rel === 'parent' ? adding.of : [adding.by]).map(nameOf).join(', ')} />
        <p class="tip">Click somebody else in the tree to change it.</p>
      {/if}
      {#if adding.mates?.length}
        <div class="mates" role="radiogroup" aria-label="With whom">
          {#each [...adding.mates, { id: null }] as one (one.id)}
            <button type="button" class="btn btn-xs" role="radio" aria-checked={adding.mate === one.id} class:chosen={adding.mate === one.id} onclick={() => (adding = { ...adding, mate: one.id })}>{one.id ? `With ${nameOf(one.id)}` : 'Other parent not known'}</button>
          {/each}
        </div>
      {/if}
    </MakeBox>
  </MakePanel>
{/if}
{#if deleting}
  <DeleteOne {wall} {...deleting} onclose={() => { const { id } = deleting; deleting = null; sheet?.regain(id); }} />
{/if}
{#if answering && offers.get(answering.id)?.length}
  <FloatingMenu anchor={answering.anchor} width={300} role="dialog" label="Proposed for {nameOf(answering.id)}" onclose={() => (answering = null)}>
    {#each offers.get(answering.id) as one (one.id)}
      <div class="proposal">
        <span dir="auto">{one.text}</span>
        <button type="button" class="btn btn-xs" onclick={() => answer(keepProposal(wall, one, one.other))}>Keep</button>
        <button type="button" class="btn btn-xs btn-ghost" onclick={() => answer(dropProposal(wall, one))}>Drop</button>
      </div>
    {/each}
  </FloatingMenu>
{/if}

<style>
  .tie {
    fill: none;
    stroke: var(--text-1);
    stroke-width: 1.4;
    opacity: 0.62;
    transition: opacity 0.18s;
  }
  .tie.c3 { stroke-width: 1.9; }
  .tie.couple { stroke-width: 2.2; }
  .tie.c1 { stroke-dasharray: 4 4; }
  .tie.words { stroke-dasharray: 2 5; }
  .tie.other,
  .tie.disputed { stroke: var(--warn); stroke-dasharray: 4 4; opacity: 0.9; }
  .tie.past { stroke-dasharray: 3 5; stroke-width: 1.6; opacity: 0.32; }
  .tie.picked { stroke: var(--accent); stroke-width: 2.8; opacity: 1; }
  .hit { fill: none; stroke: transparent; stroke-width: 12; pointer-events: stroke; }
  .hit.pressed { cursor: pointer; }
  .years {
    display: block;
    width: 100%;
    height: 100%;
    color: var(--text-2);
    font-size: 11.5px;
    font-variant-numeric: tabular-nums;
    line-height: 17px;
    text-align: center;
    white-space: nowrap;
    cursor: pointer;
  }
  .years.past { opacity: 0.62; }
  .years:hover { color: var(--text-1); opacity: 1; }
  .unknown,
  .nobody {
    border: 1px dashed var(--border-strong);
    background: var(--bg-1);
    color: var(--text-3);
    cursor: pointer;
  }
  .unknown {
    display: grid;
    place-items: center;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    font-size: 11px;
    font-weight: 700;
    line-height: 1;
  }
  .nobody {
    position: absolute;
    bottom: 0;
    left: 50%;
    height: 24px;
    padding: 0 11px;
    border-radius: 99px;
    font-size: 11.5px;
    white-space: nowrap;
    transform: translateX(-50%);
  }
  .unknown:hover,
  .nobody:hover { border-style: solid; color: var(--text-1); }
  .strings { position: absolute; top: 0; left: 0; overflow: visible; pointer-events: none; }
  .strings path { fill: none; stroke: var(--text-3); stroke-width: 1.2; stroke-dasharray: 2 4; }
  .slot { position: absolute; z-index: 5; border-radius: 2px; background: var(--accent); pointer-events: none; }
  .held { position: absolute; z-index: 6; filter: drop-shadow(0 18px 28px rgba(0, 0, 0, 0.45)); pointer-events: none; }
  .says { position: absolute; z-index: 7; padding: 4px 9px; border-radius: var(--r-md); background: var(--accent); color: var(--accent-text); font-size: 12px; font-weight: 600; white-space: nowrap; transform-origin: 0 0; pointer-events: none; }
  .says.nowhere { background: var(--bg-3); color: var(--text-2); }
  .tip { margin: -4px 0 0; color: var(--text-3); font-size: var(--fs-xs); }
  .mates { display: flex; flex-wrap: wrap; gap: 4px; }
  .mates .chosen { border-color: var(--accent); color: var(--text-1); }
  .proposal { display: flex; align-items: center; gap: 6px; padding: 5px 6px; font-size: var(--fs-sm); }
  .proposal span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
</style>
