<script>
  /**
   * The family tree: couples side by side, their children under them, on the day the wall is read.
   *
   * The tree is the case's own: whoever is tied by a parent, a child or a partner to the people
   * it starts from. Its shape holds through the years, so that turning the days only brings
   * people in where their place was kept. What the case does not say is left open rather than
   * filled in: a parent nobody knows is a "?", a brother or a sister known by the words of a tie
   * alone stands under parents unknown.
   */
  import { tick, untrack } from 'svelte';
  import ContextMenu from '../../components/ContextMenu.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import { toast } from '../../lib/state.svelte.js';
  import { dayText } from '../../lib/wall/cardFacts.js';
  import { placesAt } from '../../lib/wall/day.js';
  import { familyAt, kinOffers, planFamily, readKin } from '../../lib/wall/family.js';
  import { addFamily, addKin, leaveFamily } from '../../lib/wall/familyActs.js';
  import { addPeople, heldLines } from '../../lib/wall/orbatLines.js';
  import { readFamily, yearsOf } from '../../lib/wall/familyTree.js';
  import { dropProposal, keepProposal, setFold, setFolds } from '../../lib/wall/orbatActs.js';
  import { above, foldOrder, roomOf } from '../../lib/wall/orbatFold.js';
  import { pathOf } from '../../lib/wall/orbatLayout.js';
  import { familyShown, kinOf } from '../../lib/wall/seeds.js';
  import KinCard from './family/KinCard.svelte';
  import AddCard from './orbat/AddCard.svelte';
  import DeleteOne from './orbat/DeleteOne.svelte';
  import StartTree from './orbat/StartTree.svelte';
  import TreeCanvas from './orbat/TreeCanvas.svelte';

  let { wall, oncanvas = () => {} } = $props();

  let sheet = $state.raw(null);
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

  const LABEL = { w: 88, h: 17 };
  const boxes = $derived([
    ...[...at.here].map((id) => ({ ...plan.cards.get(id), aside: ghosts.has(id) })),
    ...at.couples.filter((union) => union.points && show.years && (past || !union.over) && wordsOf(union)).map((union) => {
      const [[left, y], [right]] = [union.points[union.points.length === 2 ? 0 : 1], union.points[union.points.length === 2 ? 1 : 2]];
      return { id: `label ${union.id}`, aside: true, union, x: (left + right) / 2 - LABEL.w / 2, y: y - LABEL.h - 2, ...LABEL };
    }),
    ...at.couples.filter((union) => union.unknown && !union.ghost && union.kids.length).map((union) => ({ id: `other ${union.id}`, aside: true, other: union, x: union.unknown.x - 9, y: union.unknown.y - 7, w: 18, h: 18 })),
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

  /** `{ rel, of: [id], by, at, mates, mate }`: who somebody is added to, and for a child with whom. */
  let adding = $state.raw(null);
  const TITLES = { parent: 'A parent of', partner: 'A partner of', child: 'A child of', sibling: 'A brother or sister of' };
  const pointOf = (event) => {
    const box = event.currentTarget?.getBoundingClientRect?.();
    return event.clientX || !box ? { x: event.clientX, y: event.clientY + 8 } : { x: box.left + box.width / 2, y: box.bottom + 6 };
  };
  function ask(rel, by, where, of = [by]) {
    if (rel === 'child') {
      const mates = at.couples.filter((union) => union.b && (union.a === by || union.b === by)).map((union) => ({ id: union.a === by ? union.b : union.a, over: union.over }));
      adding = { rel, by, of, at: where, mates, mate: (mates.find((one) => !one.over) ?? null)?.id ?? null };
    } else if (rel === 'sibling' && bornTo.has(by)) {
      adding = { rel, by, of: bornTo.get(by), at: where, asChild: true };
    } else adding = { rel, by, of, at: where };
  }
  /** A name goes to who the box was about when it was entered, whoever it is about by its turn. */
  const add = $derived.by(() => {
    const to = adding;
    return (person) => put(person, to);
  });
  async function put(person, { rel, of, mate, asChild, by }) {
    const known = (kid) => kin.parents.get(kid)?.some((row) => row.id === person.id);
    if (rel === 'parent' && of.some((kid) => hasBoth(kid) && !known(kid))) throw new Error(`${nameOf(by)} has two parents already.`);
    const id = await addKin(wall, person, { rel: asChild ? 'child' : rel, of: rel === 'child' && mate ? [...of, mate] : of });
    opened = new Set([...opened, by, ...above(kin.tree, by)]);
    await tick();
    await reveal(id);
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
  /** A name typed in the box, which a press elsewhere does not throw away. */
  let dirty = $state(false);
  let box = $state();
  /** What the first box holds, kept while more is typed in it once it has drawn somebody. */
  let typing = $state(false);
  let filing = $state(false);
  function shut() {
    const id = adding?.by;
    adding = null;
    dirty = false;
    sheet?.regain(id);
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
        !hasBoth(id) && { label: 'Add a parent', icon: 'plus', run: () => ask('parent', id, where) },
        { label: 'Add a partner', icon: 'plus', run: () => ask('partner', id, where) },
        { label: 'Add a child', icon: 'plus', run: () => ask('child', id, where) },
        { label: 'Add a brother or sister', icon: 'plus', run: () => ask('sibling', id, where) },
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

  function onkey(event, id) {
    if (event.key === 'Escape' && wall.state.sel) {
      wall.pick(null);
      return true;
    }
    if (event.key !== ' ' || !id || event.ctrlKey || event.metaKey || event.altKey || !event.target.closest('[data-card]')) return false;
    if (holds(id)) fold(id, !isFolded(id));
    return true;
  }

  // -- what the bar and the other panels ask of it -----------------------------------------------

  let lit = $state.raw(new Map());
  let stamp = 0;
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
    lit = new Map([[id, ++stamp]]);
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
    const cards = boxes.filter((box) => !box.union && !box.other).map(({ id, x, y, w, h }) => {
      if (ghosts.has(id)) return { id, kind: 'ghost', name: 'Parents unknown', under: '', x, y, w, h, folded: null };
      const dates = yearsOf(facts.scene.entities[id], wall.day);
      const hidden = plan.inside.get(id);
      return { id, kind: 'person', name: nameOf(id), under: show.years ? dates : '', dates, x, y, w, h, folded: hidden ? { count: hidden.units, lost: 0, news: hidden.news || hidden.disputed } : null };
    });
    return {
      box: plan.box, zones: [], cards,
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
  untrack(() => oncanvas({
    reveal, add: bring,
    list: async (lines) => {
      const here = wall.mark();
      const held = await lists.held(lines);
      if (here()) await lists.add(lines, held);
    },
    fit: (ids = null) => sheet?.fit(ids),
    zoom: (factor) => sheet?.zoom(factor),
    visible: () => sheet?.camera.visible(),
    drawing: draw,
    takes: ['person'],
    levels: true,
    past: true,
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
      onclick={(event) => ask('parent', box.other.kids[0].id, pointOf(event), box.other.kids.map((kid) => kid.id))}>?</button>
  {:else if box.aside}
    {@const kids = ghosts.get(box.id)?.kids ?? []}
    <button type="button" class="nobody" tabindex="-1" title="Known as brothers and sisters. Add a parent of theirs" onclick={(event) => ask('parent', kids[0].id, pointOf(event), kids.map((kid) => kid.id))}>Parents unknown</button>
  {:else if facts.scene.entities[box.id]}
    <KinCard entity={facts.scene.entities[box.id]} name={nameOf(box.id)} years={yearsOf(facts.scene.entities[box.id], wall.day)} home={show.homes ? homeOf(box.id) : ''} late={at.late.has(box.id)}
      picked={picked === box.id} {active} {show} doubt={doubtOf(box.id)} full={hasBoth(box.id)} holds={holds(box.id)} folded={isFolded(box.id)} inside={plan.inside.get(box.id)}
      waiting={offers.get(box.id) ?? []} oncard={() => wall.pick('entity', box.id)} onmenu={(event) => openMenu(event, box.id)} onadd={(rel, event) => ask(rel, box.id, pointOf(event))}
      onfold={() => fold(box.id, !isFolded(box.id))} onwaiting={(event) => (answering = { id: box.id, anchor: event.currentTarget })} />
  {/if}
{/snippet}

<TreeCanvas bind:this={sheet} {wall} part="family" label="Family tree" {boxes} {lines} whole={room ? plan.box : null} first={spec.family.roots[0] ?? null} {lit} {card} {line} {onkey} onground={() => wall.pick(null)}>
  <StartTree asks={bare} busy={typing || filing} title="Whose family is this?" words="Pick somebody of the case, with their parents, partners and children, type a new name, or paste a list: what is indented is a child of the line above it.">
    <AddCard caseId={wall.state.caseId} type="person" fresh={[wall.state.scene, wall.state.redos]} {lists} bind:dirty={typing} bind:filing onadd={(person) => addFamily(wall, person)} onclose={bare ? null : () => {}} />
  </StartTree>
</TreeCanvas>

<ContextMenu {menu} onclose={() => (menu = null)} />

{#if adding}
  <FloatingMenu at={adding.at} width={320} role="dialog" label="Add somebody" column stays={dirty} onclose={() => box?.close()}>
    <AddCard bind:this={box} caseId={wall.state.caseId} type="person" title="{TITLES[adding.rel]} {(adding.rel === 'parent' ? adding.of : [adding.by]).map(nameOf).join(', ')}" exclude={[adding.by, ...adding.of]} bind:dirty onadd={add} onclose={shut}>
      {#if adding.mates?.length}
        <div class="mates" role="radiogroup" aria-label="With whom">
          {#each [...adding.mates, { id: null }] as one (one.id)}
            <button type="button" class="btn btn-xs" role="radio" aria-checked={adding.mate === one.id} class:chosen={adding.mate === one.id} onclick={() => (adding = { ...adding, mate: one.id })}>{one.id ? `With ${nameOf(one.id)}` : 'Other parent not known'}</button>
          {/each}
        </div>
      {/if}
    </AddCard>
  </FloatingMenu>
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
  .mates { display: flex; flex-wrap: wrap; gap: 4px; }
  .mates .chosen { border-color: var(--accent); color: var(--text-1); }
  .proposal { display: flex; align-items: center; gap: 6px; padding: 5px 6px; font-size: var(--fs-sm); }
  .proposal span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
</style>
