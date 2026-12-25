<script>
  /**
   * The free wall: cards placed by hand, tied to each other, with the wall's own notes, theories
   * and frames among them.
   *
   * A tie drawn here is the case's: it is filed through the same routes as everywhere and shows on
   * every wall. Where a card lies, what is framed and what is only written here is this wall's
   * (`lib/wall/peopleEdits.js`), and taking a card off never deletes anybody.
   *
   * Every card has a box known before it is drawn (`peopleCards.js`), so 300 of them are placed,
   * tied and left undrawn when out of sight without asking the page to measure one. While a card
   * is in the hand only what touches it is worked out again (`boxes`, `routes`).
   */
  import { onDestroy, tick, untrack } from 'svelte';
  import ConfirmDialog from '../../components/ConfirmDialog.svelte';
  import ContextMenu from '../../components/ContextMenu.svelte';
  import Icon from '../../components/Icon.svelte';
  import MergeSubjects from '../../components/MergeSubjects.svelte';
  import { lookupEntity } from '../../lib/catalog.js';
  import { listenForPaste } from '../../lib/clipboardPaste.js';
  import { carriesEntities, carriesOutsideFiles, droppedEntities, leftZone } from '../../lib/drag.js';
  import { entityLabel, entityTypes, hasImageGallery, typeIcon } from '../../lib/entityTypes.svelte.js';
  import { fromPlugin, keyTarget, takesTyping } from '../../lib/keyTarget.js';
  import { shortcut } from '../../lib/keys.js';
  import { uploadFiles } from '../../lib/mediaImport.js';
  import { overlayHoldsKeys } from '../../lib/overlayStack.js';
  import { toast, uiState } from '../../lib/state.svelte.js';
  import { RESTORABLE } from '../../lib/trash.js';
  import { around, CLICK_SLOP, createCamera, touch } from '../../lib/wall/camera.svelte.js';
  import { addPictures, keep, onItsClock, refuse, remove as removeTie } from '../../lib/wall/cardActs.js';
  import { LEVELS, sideOf, tieOf } from '../../lib/wall/cardFacts.js';
  import { endAt, nameAt } from '../../lib/wall/day.js';
  import { holdsKeys } from '../../lib/wall/keys.js';
  import { linesIn, LINES } from '../../lib/wall/lines.js';
  import { readName, typeOf } from '../../lib/wall/making.js';
  import { openingOf } from '../../lib/wall/opening.js';
  import { APART, cardsOf, coreOf, entityFor, familyColour, freeSpot, guessType, MADE, MADE_MORE, nextCard, shapeOf, sizeOf, snap, standOff } from '../../lib/wall/peopleCards.js';
  import { drawLine, frames as framesOf, groupUp, moveTo, ownId, regroup, takeOff } from '../../lib/wall/peopleEdits.js';
  import { tidy } from '../../lib/wall/peopleLayout.js';
  import { heldOf } from '../../lib/wall/peopleFind.js';
  import { tieOffers } from '../../lib/wall/peopleOffers.js';
  import { besideTie, createPlaces } from '../../lib/wall/peoplePlaces.svelte.js';
  import { caseHolds, fromTheCase } from '../../lib/wall/peopleStart.js';
  import { isUnknown } from '../../lib/wall/peopleFace.js';
  import { along, curve, detours, lanes, linesOf, seats, tiesAt, weighed, wordRoom } from '../../lib/wall/peopleTies.js';
  import { homesAt, leadersAt, underName } from '../../lib/wall/peopleUnder.js';
  import { wayBetween } from '../../lib/wall/peopleWay.js';
  import { dayNeeded, filed } from '../../lib/wall/peopleWords.js';
  import EmptyWall from './make/EmptyWall.svelte';
  import CardActs from './orbat/CardActs.svelte';
  import AddCard from './people/AddCard.svelte';
  import Around from './people/Around.svelte';
  import Card from './people/Card.svelte';
  import Note from './people/Note.svelte';
  import TieWords from './people/TieWords.svelte';
  import WayStrip from './people/WayStrip.svelte';

  let { wall, oncanvas } = $props();

  /** What a card can be: whoever and whatever the case holds, and what shows them. */
  const NAMED = [...MADE, ...MADE_MORE];
  const TAKES = [...NAMED, 'network', 'media', 'capture', 'social-post', 'proof', 'publication', 'bookmark', 'collage', 'map-plate', 'horizon-view', 'note'];
  /** Where a theory stands: still open, ahead of the others, or given up. */
  const THEORY_STATES = [
    { id: 'open', act: 'Open it again', icon: 'help' },
    { id: 'leading', act: 'The likeliest so far', icon: 'star', title: 'Ahead of the other theories, for now' },
    { id: 'dropped', act: 'Drop it', icon: 'x', title: 'It stays on the wall, struck through, with why' },
  ];
  const TINTS = [
    { id: null, label: 'Plain' }, { id: 'actor', label: 'Blue' }, { id: 'place', label: 'Green' }, { id: 'class', label: 'Yellow' },
    { id: 'claim', label: 'Pink' }, { id: 'identifier', label: 'Violet' },
  ];

  const spec = $derived(wall.state.spec);
  const people = $derived(spec.people);
  const show = $derived(spec.show);
  const sel = $derived(wall.state.sel);
  const many = $derived(wall.state.many);
  const caseId = $derived(wall.state.caseId);
  const doing = (go) => Promise.resolve().then(go).catch((error) => toast(error.message, 'danger'));
  /** How much a note holds, as the server keeps it. */
  const NOTE = 2000;

  let host = $state();
  const camera = createCamera(() => host, { min: 0.1, max: 2.6 });
  const places = createPlaces();

  // -- what is drawn -----------------------------------------------------------------------

  const cards = $derived(cardsOf(spec, wall.state.scene.entities));
  const freeCard = (id) => people.free.find((card) => card.id === id);

  /** What each card says that day. */
  const faces = $derived.by(() => {
    const [facts, day] = [wall.facts, wall.day];
    const [leaders, homes] = [leadersAt(facts, day), homesAt(facts, day)];
    return new Map(cards.filter((card) => card.entity).map(({ id, entity, shape }) => [id, {
      name: nameAt(facts, id, day) || entity.label,
      under: underName(entity, { facts, day, leaders, homes }),
      side: shape === 'unit' ? sideOf(facts, spec, id, day) : 'unknown',
      ended: entity.type === 'organization' && Boolean(endAt(facts, id, day)),
      family: familyColour(entity.type),
    }]));
  });
  const nameOf = (id) => faces.get(id)?.name ?? freeCard(id)?.text ?? wall.entity(id)?.label ?? '';

  /** The cards in the hand. */
  let held = $state.raw(new Set());
  /** Where a new card comes from: the one it was brought in by. */
  const origins = new Map();
  let settled = false;
  $effect.pre(() => {
    const wanted = new Map(cards.map((card) => [card.id, { x: card.x, y: card.y }]));
    untrack(() => {
      places.settle(wanted, { now: !settled, from: (id) => origins.get(id) });
      origins.clear();
      settled ||= cards.length > 0;
    });
  });

  // each keeps what it answered last where nothing moved, so what did not move is not drawn again
  let lastBoxes = new Map();
  const boxes = $derived.by(() => {
    void places.tick;
    const out = new Map();
    for (const card of cards) {
      const at = places.of(card.id) ?? card;
      const had = lastBoxes.get(card.id);
      out.set(card.id, had?.card === card && had.x === at.x && had.y === at.y ? had : { ...card, card, x: at.x, y: at.y });
    }
    return (lastBoxes = out);
  });

  /** The part of the wall worth drawing: what is on screen, and half a screen around it. */
  let region = null;
  const area = $derived.by(() => {
    const seen = camera.visible(0);
    if (region && seen.x >= region.x && seen.y >= region.y && seen.x + seen.w <= region.x + region.w && seen.y + seen.h <= region.y + region.h && region.w < seen.w * 4) return region;
    return (region = camera.visible(Math.max(400, camera.width / 2)));
  });
  // the note being written in stays drawn out of sight: its words are only in its field until then
  const shown = $derived([...boxes.values()].filter((box) => touch(box, area) || held.has(box.id) || box.id === editing));

  /** 'less' shows who is tied to whom, 'usual' the words too, 'all' since when. */
  const level = $derived(show.level ?? 'usual');
  const allTies = $derived(tiesAt({ facts: wall.facts, spec, day: wall.day, show: { waiting: level !== 'less', past: show.past, dates: level === 'all' }, picked: sel?.id }));
  const undrawn = $derived(new Set(show.sure ?? []));
  const ties = $derived(undrawn.size ? allTies.filter((tie) => tie.kind === 'line' || tie.waiting || tie.id === sel?.id || !undrawn.has(tie.confidence)) : allTies);
  const laneOf = $derived(lanes(ties));
  /** What goes round a card in its way. Worked out once the cards are set down, not at every step of the hand. */
  let lastBends = new Map();
  const bends = $derived.by(() => {
    void places.tick;
    return held.size || places.moving ? lastBends : (lastBends = detours(ties, boxes, laneOf));
  });
  let lastRoutes = new Map();
  const routes = $derived.by(() => {
    const out = new Map();
    for (const tie of ties) {
      const [a, b] = [boxes.get(tie.from), boxes.get(tie.to)];
      if (!a || !b) continue;
      const lane = laneOf.get(tie.key) + (bends.get(tie.key) ?? 0);
      const had = lastRoutes.get(tie.key);
      out.set(tie.key, had?.tie === tie && had.a === a && had.b === b && had.lane === lane ? had : { key: tie.key, tie, a, b, lane, ...curve(coreOf(a), coreOf(b), lane) });
    }
    return (lastRoutes = out);
  });
  const shownRoutes = $derived([...routes.values()].filter(({ p, q, c }) => {
    const [left, top] = [Math.min(p.x, q.x, c.x), Math.min(p.y, q.y, c.y)];
    return touch({ x: left, y: top, w: Math.max(p.x, q.x, c.x) - left, h: Math.max(p.y, q.y, c.y) - top }, area);
  }));

  /** Far off, the words are too small to read and only slow the drawing. */
  const near = $derived(camera.k > 0.38);
  /** Lines, rings and words are drawn larger the further off they are seen, in steps: a value that
      moved with every notch of the wheel would redraw every card. */
  const fine = $derived(camera.k > 0.88 ? 1 : camera.k > 0.6 ? 1.25 : camera.k > 0.4 ? 1.6 : camera.k > 0.24 ? 2.2 : 3.2);
  const wordy = $derived(near && level !== 'less');
  /** The room the words of a tie take at that size, on the lines they are written on. */
  const wordSize = (large) => ({ tie }) => { const { w, h } = wordRoom(tie); return { w: w * large, h: h * large }; };
  let lastSeats = new Map();
  let lastTags = new Map();
  const tags = $derived.by(() => {
    if (!wordy) return [];
    // in the hand, words stay at their share of the line; they find a clear seat once it is set down
    if (!held.size) lastSeats = seats(shownRoutes, shown, wordSize(Math.min(fine, 1.6)));
    const out = new Map();
    for (const route of shownRoutes) {
      if (!route.tie.words) continue;
      const share = lastSeats.get(route.key) ?? 0.5;
      const had = lastTags.get(route.key);
      out.set(route.key, had?.route === route && had.share === share ? had : { route, share, ...along(route, share) });
    }
    return [...(lastTags = out).values()];
  });

  const frames = $derived(framesOf(people.groups, boxes, held));
  const outside = $derived(level === 'less' ? {} : (wall.state.scene.outside ?? {}));
  /** Where a tie starts is shown on every card until there is one. */
  const teaching = $derived(!allTies.length && cards.length < 12);

  // -- where it is looked at from ----------------------------------------------------------

  /** From this zoom up a name is read: 11 pixels, as large as it is drawn from there. */
  const READ = 0.71;
  let looked = false;
  $effect(() => {
    if (looked || !camera.width || !camera.height) return;
    looked = true;
    untrack(() => {
      const kept = spec.camera.people;
      // back from another reading the eye is where it was; a wall just opened is one that can be read
      if (!wall.firstLook('people')) return void (camera.restore(kept) || fit({ now: true }));
      if (!(kept?.k >= READ && camera.restore(kept) && inSight() >= Math.min(2, cards.length))) first();
    });
  });
  /** The whole wall. */
  function fit({ now = false } = {}) {
    camera.fit(around(cards, 8) ?? { x: -300, y: -200, w: 600, h: 400 }, null, { now });
  }
  /** The first look at it: whole when its names can be read so, else about the card with the most ties. */
  function first() {
    const whole = around(cards, 8);
    if (!whole) return fit({ now: true });
    const ends = new Map();
    for (const { from, to } of allTies) for (const id of [from, to]) ends.set(id, (ends.get(id) ?? 0) + 1);
    const on = cards.reduce((most, card) => ((ends.get(card.id) ?? 0) > (ends.get(most.id) ?? 0) ? card : most));
    camera.restore(openingOf({ whole, on, size: { width: camera.width, height: camera.height }, covered: camera.covered(), least: READ }));
    // a wall about one card has the others all round it, past the edges: the whole of it says more then
    if (new Set(allTies.flatMap(({ from, to }) => (from === on.id ? [to] : to === on.id ? [from] : []))).size * 2 > cards.length && inSight() < cards.length) fit({ now: true });
  }
  /** How many cards have their middle on screen, clear of what lies over the wall. */
  function inSight() {
    const over = camera.covered();
    return cards.filter((card) => {
      const at = camera.toScreen(card.x + card.w / 2, card.y + card.h / 2);
      return at.x > over.l && at.y > over.t && at.x < camera.width - over.r && at.y < camera.height - over.b;
    }).length;
  }
  // cards brought in on an empty wall from elsewhere, a file or another tab: the eye goes to them
  let had = 0;
  $effect(() => {
    const now = cards.length;
    if (!looked) return;
    untrack(() => { if (!had && now && !inSight()) first(); });
    had = now;
  });
  // a program had it laid out again: what the eye was on is elsewhere now
  let laid = untrack(() => wall.state.laid);
  $effect(() => {
    const now = wall.state.laid;
    if (now === laid) return;
    laid = now;
    if (looked) void tick().then(() => fit());
  });
  // kept with the next save: looking about is not a change to the wall, and an empty one shows nothing
  $effect(() => {
    void camera.x; void camera.y; void camera.k;
    if (camera.moving || !looked || !camera.width) return;
    const some = cards.length > 0;
    untrack(() => {
      if (some) spec.camera.people = camera.place();
      else if (spec.camera.people) delete spec.camera.people;
    });
  });
  /** The middle of what no panel covers, in world units. */
  function middle() {
    const over = camera.covered();
    const box = host.getBoundingClientRect();
    return camera.toWorld(box.left + (over.l + camera.width - over.r) / 2, box.top + (over.t + camera.height - over.b) / 2);
  }
  /** A world point in the window, for what floats beside it. */
  function onPage(point) {
    const box = host.getBoundingClientRect();
    const at = camera.toScreen(point.x, point.y);
    return { x: box.left + at.x, y: box.top + at.y };
  }
  const pageBox = (box) => ({ ...onPage(box), w: box.w * camera.k, h: box.h * camera.k });
  function reveal(id) {
    const route = [...routes.values()].find(({ tie }) => tie.id === id || tie.key === id);
    const box = boxes.get(id) ?? frames.find((frame) => frame.id === id) ?? (route && around([route.a, route.b]));
    if (box) camera.reveal(box, null, { at: camera.k < 0.5 ? 0.9 : null });
  }

  // -- putting cards on it -----------------------------------------------------------------

  let fresh = $state.raw(new Set());
  const known = (what) => (typeof what === 'string' ? (wall.entity(what) ?? { id: what }) : what);

  /**
   * Put entities on the wall: near `at` when given, else where the eye is. `by` is the card they
   * are brought in by, which they come out of, `off` the one they are about to be tied to, `on` the
   * wall as the act of several steps this is part of is given it (`together`). Answers their ids.
   */
  async function add(what, { at = null, by = null, hand = false, off = null, on = wall } = {}) {
    const list = [what].flat().map(known);
    const ids = list.map(({ id }) => id);
    const missing = list.filter(({ id }) => !(id in people.cards));
    if (!missing.length) {
      if (ids.length === 1) {
        wall.pick('entity', ids[0]);
        reveal(ids[0]);
      }
      return ids;
    }
    const from = by ? boxes.get(by) : null;
    const centre = at ?? (from ? { x: from.x + from.w / 2, y: from.y + from.h / 2 } : middle());
    const taken = [...boxes.values()];
    const spots = new Map();
    for (const entity of missing) {
      const size = sizeOf({ shape: entity.type ? shapeOf(entity, spec) : 'person' });
      const other = off && boxes.get(off);
      const spot = freeSpot(other ? standOff(other, centre, size) : centre, size, taken, hand ? 6 : APART);
      taken.push({ ...spot, ...size });
      spots.set(entity.id, spot);
      if (from) origins.set(entity.id, { x: from.x, y: from.y });
    }
    fresh = new Set(spots.keys());
    await on.edit(missing.length > 1 ? `Put ${missing.length} cards on the wall` : `Put ${missing[0].label ?? 'a card'} on the wall`, (next) => moveTo(next, spots, { auto: !hand }));
    await tick();
    const cardsIn = [...spots.keys()].map((id) => boxes.get(id)).filter(Boolean);
    // already in sight, the wall stays still under the eye
    if (camera.sees(around(cardsIn))) return ids;
    const landed = around(cardsIn, 20);
    if (landed && spots.size > 1 && (landed.w * camera.k > camera.width || landed.h * camera.k > camera.height)) fit();
    else if (landed) camera.reveal(landed);
    return ids;
  }

  /** A card of the wall's own, open to be written in. */
  async function write(kind, { at = null, text = '' } = {}) {
    const id = ownId(kind);
    const spot = freeSpot(at ?? middle(), sizeOf({ kind, text }), [...boxes.values()], 16);
    fresh = new Set([id]);
    await wall.edit(kind === 'theory' ? 'Added a theory' : 'Added a note', (next) => { next.people.free.push({ id, kind, text, ...spot }); });
    if (!text) editing = id;
    await tick();
    if (boxes.has(id)) camera.reveal(boxes.get(id));
    return id;
  }

  /**
   * A list on the wall, `held` being what the case has of it already, which is not made twice
   * (`heldOf`). `tie` is what each is tied to, and how (`tieNew`).
   */
  function addAll(lines, held = null, tie = null, { at = null, onstep = () => {} } = {}) {
    return wall.together(`Added ${lines.length} cards`, async (wall) => {
      const known = held ?? await heldOf(caseId, lines);
      const entities = [];
      for (const [i, { type, label, attrs }] of lines.entries()) {
        entities.push(known[i] ?? await wall.addEntity({ type, label, attrs }));
        onstep(i + 1);
      }
      const ids = await add(entities, { at, on: wall });
      if (tie?.reading) for (const id of ids) await tieNew(wall, id, tie);
      return ids;
    });
  }
  /** What the field of the bar found: one of the case, or a list pasted in it. */
  const place = (row) => (row.kind === 'many' ? addAll(row.lines) : add(row.entity));

  /** How many people and units the case holds, counted while the wall is empty. */
  let holds = $state(0);
  $effect(() => {
    // again after an undo: it empties the wall before it is done with the case
    void wall.state.scene; void wall.state.redos;
    if (!bare) return undefined;
    let live = true;
    caseHolds(caseId).then((held) => { if (live) holds = held.people + held.groups; }, () => {});
    return () => (live = false);
  });
  let laying = $state(false);
  /** The people and units of the case laid out on the wall. */
  function layOut() {
    const here = wall.mark();
    laying = true;
    return doing(async () => {
      const { cards: found } = (await fromTheCase(caseId)).people;
      if (!here()) return;
      // a card set down meanwhile stands where it was put
      await wall.edit('Laid out the case', (next) => { next.people.cards = { ...found, ...next.people.cards }; });
      await tick();
      fit();
    }).finally(() => (laying = false));
  }

  function lift(ids) {
    const mine = ids.filter((id) => !freeCard(id));
    const name = ids.length > 1 ? `${ids.length} cards` : nameOf(ids[0]) || 'a card';
    clear();
    const label = mine.length ? `Took ${name} off the wall` : ids.length > 1 ? 'Deleted some notes' : 'Deleted a note';
    void wall.edit(label, (next) => takeOff(next, ids));
    if (mine.length) toast(`${mine.length > 1 ? `${mine.length} cards are` : `${name} is`} off this wall, and still in the case.`, 'info', 6000, { label: 'Undo', onClick: wall.undoLast(label) });
  }

  /** Why laying out moved nothing, and whether the cards placed by hand can be laid out too: `{ why, rest }`. */
  let stands = $state.raw(null);
  /** Lay out what the app placed, or what is picked, around what a hand placed. */
  async function tidyUp({ whole = false } = {}) {
    stands = null;
    if (!cards.length) return;
    const movable = new Set(whole ? cards.map((card) => card.id) : many.length > 1 ? many : cards.filter((card) => people.cards[card.id]?.auto).map((card) => card.id));
    const spots = tidy(cards, allTies, movable, people.groups);
    if (!cards.some(({ id, x, y }) => spots.has(id) && (spots.get(id).x !== x || spots.get(id).y !== y))) {
      const rest = !whole && movable.size < cards.length;
      const why = !movable.size ? 'You placed every card here yourself, so none was moved.' : rest ? 'The others already stand by their ties. Those you placed were not moved.' : 'They already stand by their ties.';
      stands = { why, rest };
      return;
    }
    await wall.edit(movable.size === cards.length ? 'Laid out the wall' : `Laid out ${movable.size === 1 ? 'a card' : `${movable.size} cards`}`, (next) => moveTo(next, spots, { auto: true }));
    await tick();
    fit();
  }

  // -- ties --------------------------------------------------------------------------------

  /** A tie being drawn: `{ from, at: { x, y }, over, sticky }`, `sticky` once the pointer let go. */
  let pulling = $state(null);
  /** The two cards whose tie waits for its words: `{ from, to, at, line, ties, again? }`, `again` what the case refused. */
  let asking = $state.raw(null);
  /** The card whose ties off the wall are listed. */
  let beyond = $state.raw(null);
  let menu = $state.raw(null);
  /** The note being written in. */
  let editing = $state(null);
  /** The group being named, and its words. */
  let naming = $state(null);

  function endOf(id) {
    const free = freeCard(id);
    return free ? { id, type: null, label: free.text || (free.kind === 'theory' ? 'This theory' : 'This note') } : { ...wall.entity(id), label: nameOf(id) };
  }
  const between = (from, to) => allTies.filter((tie) => tie.kind !== 'line' && ((tie.from === from && tie.to === to) || (tie.from === to && tie.to === from)));
  function ask(from, to, line = null, again = null) {
    // a place is where the other one is, whichever of the two the line was drawn from
    if (wall.entity(from)?.type === 'place' && wall.entity(to) && wall.entity(to).type !== 'place') [from, to] = [to, from];
    const [a, b] = [boxes.get(from), boxes.get(to)];
    if (!a || !b || a === b) return;
    asking = {
      from: endOf(from), to: endOf(to), line, again,
      at: besideTie(pageBox(a), pageBox(b), { w: window.innerWidth, h: window.innerHeight }),
      ties: between(from, to),
    };
  }
  /**
   * File a tie as it was said: the case's where it has one for the two, else a line of this wall.
   * `on` is the wall as whoever asks has it (`together`). Answers the sighting it made, if it is one.
   */
  async function tieUp(on, { from, to, reading, when = null, line = null }) {
    if (from.type && to.type && reading.kind !== 'wall') {
      const { link, statement } = filed(reading, from, to, when);
      if (link) return void await on.tie(link);
      const here = wall.mark();
      // an hour at a place is on that place's clock
      const clock = statement.at ? await onItsClock(on, statement.when, { id: statement.at }) : {};
      if (!here()) throw new Error('That tie was not filed: its wall was left first.');
      const { id } = await on.say({ ...statement, ...clock });
      return reading.moment ? id : undefined;
    }
    // a line with a side is read by its colour, and needs no words
    const { side = 0 } = reading;
    const text = side || reading.id === 'line' ? '' : reading.words;
    return void await on.edit(line ? 'Edited a line' : 'Drew a line', (next) => {
      const drawn = line && next.people.lines.find((one) => one.id === line);
      if (drawn) Object.assign(drawn, { text, side });
      else drawLine(next, { from: from.id, to: to.id, text, side });
    });
  }
  function answer({ held: already, reading, when, text: typed = '' }) {
    const asked = asking;
    letGo();
    if (already) return wall.pick(already.kind, already.id);
    const here = wall.mark();
    return doing(async () => {
      try {
        const seen = await tieUp(wall, { ...asked, reading, when });
        // a sighting is worth its source: its card asks for it
        if (seen && here()) wall.pick('statement', seen);
      } catch (error) {
        // refused, it is asked again with what was typed
        if (!asking && here() && (typed || when)) asking = { ...asked, again: { text: typed, when } };
        throw error;
      }
    });
  }
  /** The question is answered or given up: the keyboard goes to the card the box just made, if one asked it. */
  function letGo() {
    asking = null;
    void toMade();
  }
  /** The two cards being made one: `{ entity, other, here }`, `here` whether their wall is still open. */
  let same = $state.raw(null);
  function askSame() {
    const { from, to } = asking;
    asking = null;
    const [one, two] = [wall.entity(from.id), wall.entity(to.id)];
    // the one with a name is the one to keep
    same = { ...(isUnknown(one) && !isUnknown(two) ? { entity: two, other: one } : { entity: one, other: two }), here: wall.mark() };
  }
  function madeOne({ merge, survivor }) {
    const { here } = same;
    const other = survivor.id === same.entity.id ? same.other : same.entity;
    same = null;
    const said = `${other.label} and ${survivor.label} are one card now, on every wall.`;
    // the wall open by now may be of another case: how to part them is not its to remember
    if (!here()) return void toast(said, 'ok');
    void doing(async () => {
      const label = `Made ${other.label} and ${survivor.label} one`;
      await wall.joined({ merge, survivor: survivor.id, other: other.id, label });
      if (!here()) return;
      wall.pick('entity', survivor.id);
      toast(said, 'ok', 8000, { label: 'Undo', onClick: wall.undoLast(label) });
    });
  }
  function cardUnder(point) {
    let found = null;
    for (const box of boxes.values()) if (point.x >= box.x && point.x <= box.x + box.w && point.y >= box.y && point.y <= box.y + box.h) found = box;
    return found;
  }

  // -- the way between two cards -----------------------------------------------------------

  /** `{ from, to }`, `to` null until the other card is pressed. */
  let way = $state.raw(null);
  const steps = $derived(way?.to ? wayBetween(allTies, way.from, way.to) : null);
  const lit = $derived(steps && { ties: new Set(steps.map((step) => step.tie.key)), cards: new Set([way.from, ...steps.map((step) => step.to)]) });
  function startWay(id) {
    if (!boxes.has(id)) return;
    pulling = null;
    way = { from: id, to: null };
    void focusOn(id);
  }
  async function reach(id) {
    if (id === way.from) return;
    way = { ...way, to: id };
    // the panel is back by then, and is not to cover the way
    await tick();
    if (lit) camera.fit(around([...lit.cards].map((one) => boxes.get(one)), 30), null, { most: 1 });
  }

  /** The end of a pull: on a card the words are asked, on the ground who stands there. */
  function finish(point) {
    const { from } = pulling;
    const over = cardUnder(point);
    pulling = null;
    if (over?.id === from) return;
    if (over) ask(from, over.id);
    else create('person', { by: from, at: point });
  }
  function pull(event, from) {
    if (event.button) return;
    event.preventDefault();
    event.stopPropagation();
    // the keyboard goes where the hand is, and comes back here from the box the tie opens
    event.currentTarget.closest('[data-card]')?.focus({ preventScroll: true });
    pulling = { from, at: camera.toWorld(event.clientX, event.clientY), over: null, sticky: false };
    track(event, {
      move: (point) => (pulling = { ...pulling, at: point, over: cardUnder(point)?.id ?? null }),
      // pressed and not dragged: the next press says where it goes
      up: (point, moved) => (moved ? finish(point) : (pulling = { ...pulling, sticky: true })),
      cancel: () => (pulling = null),
    });
  }
  function startTie(id) {
    const box = boxes.get(id);
    if (box) pulling = { from: id, at: { x: box.x + box.w + 60, y: box.y + box.h / 2 }, over: null, sticky: true };
  }

  // -- creating ----------------------------------------------------------------------------

  /**
   * What the box that creates is making: `{ turn, kind, by, at, hand, list }`. `by` is the card it
   * is tied to, `at` where it stands, `hand` when somebody pointed there, and `turn` tells one
   * opening of the box from the next.
   */
  let making = $state.raw(null);
  let turns = 0;
  let maker = $state();
  /** The name in it, written on the card to come. */
  let nameTyped = $state('');
  /** One is on its way: its card takes the place drawn for it. */
  let landing = $state(false);
  /** The last card it made, which has the keyboard once the box is shut. */
  let made = null;

  /** The card picked, which a new one is tied to. */
  const picked = $derived(sel && ['entity', 'free'].includes(sel.kind) && boxes.has(sel.id) ? sel.id : null);
  /** A card in a sentence: a note or a theory has no name. */
  const called = (id) => { const free = freeCard(id); return !free ? nameOf(id) : free.kind === 'theory' ? 'this theory' : 'this note'; };

  function create(kind, { by = null, at = null, name = '', list = false } = {}) {
    making = { turn: (turns += 1), kind, by: by && boxes.has(by) ? by : null, at: at ?? middle(), hand: Boolean(at), list };
    nameTyped = name;
    made = null;
    void showPlace();
  }
  /** From the bar: the box already open turns to that kind, with what is typed in it. */
  function createFrom(kind) {
    if (!making || making.list) return create(kind, { by: picked });
    making = { ...making, kind };
    maker?.ready();
    return undefined;
  }
  /** What was typed, pasted or dropped as text: a list is read before it is filed, a name opens the box, prose is a note. */
  function fromText(text, { by = null, at = null } = {}) {
    const said = String(text ?? '').trim();
    if (!said) return undefined;
    const many = said.includes('\n');
    if (many && (linesIn(text, NAMED) || said.split('\n').length > LINES)) return create('person', { at, list: text });
    if (many || guessType(said) === 'note') {
      if (said.length > NOTE) return void toast(`A note has 2,000 characters at most, this one would have ${said.length.toLocaleString('en')}.`, 'warn');
      return void doing(() => write('note', { at, text: said }));
    }
    const name = said.replace(/\s+/g, ' ');
    const { type, attrs } = entityFor(name);
    return create(attrs.echelon ? 'unit' : type, { by, at, name });
  }

  /** Where the card to come stands, drawn until it is there: `{ entity, shape, x, y, w, h }`. */
  const coming = $derived.by(() => {
    if (!making || making.list) return null;
    const { kind, by, at, hand } = making;
    const type = typeOf(kind);
    const entity = { type, label: nameTyped.trim(), attrs: readName(nameTyped, kind) };
    const shape = kind === 'unit' ? 'unit' : shapeOf(entity, spec);
    const size = sizeOf({ shape });
    const from = by && boxes.get(by);
    const centre = from && !hand ? { x: from.x + from.w / 2, y: from.y + from.h / 2 } : at;
    return { entity, shape, ...freeSpot(from ? standOff(from, centre, size) : centre, size, [...boxes.values()], hand ? 6 : APART), ...size };
  });
  /** Once its name is entered and its card on its way, nothing more is drawn for it. */
  const drawn = $derived(landing && !nameTyped.trim() ? null : coming);
  /** What the box stands beside: the card to come, and the one it is tied to when that is next to it. */
  let lastBeside = null;
  const beside = $derived.by(() => {
    if (!coming) return null;
    if (!drawn) return lastBeside;
    const from = !making.hand && making.by && boxes.get(making.by);
    const { x, y, w } = pageBox(around(from ? [from, coming] : [coming]));
    return (lastBeside = { left: x, right: x + w, top: y });
  });
  /** Bring that place in view, with the room its box takes beside it unless somebody pointed there. */
  async function showPlace() {
    await tick();
    if (!coming) return;
    const over = camera.covered();
    if (!making.hand) over.r = Math.max(over.r, Math.min(380, camera.width / 3));
    const from = making.by && boxes.get(making.by);
    camera.reveal(around(from && !making.hand ? [from, coming] : [coming]), over);
  }
  /** While the box is open, what is pressed says whom the new one is tied to, or where it stands. */
  function aimAt(change) {
    making = { ...making, ...change };
    void showPlace();
    maker?.ready();
  }

  /** Tie a new card as its box said. Answers what is left to ask, `{ from, to, again }`, or the sighting it made. */
  async function tieNew(on, id, { to, turned, reading, when, words }) {
    const [from, end] = turned ? [to, endOf(id)] : [endOf(id), to];
    const ties = between(from.id, end.id);
    const known = reading?.kind !== 'wall' && ties.length && tieOffers({ from, to: end, ties }).rows.find((row) => row.id === reading?.id);
    // one of the case may be tied to it already: that is not said twice, nor said again in no words
    if (known?.held || (known && reading.type === 'associated-with' && !reading.nature)) return null;
    const again = { text: words || (reading?.words ?? ''), when: when ?? '' };
    if (!reading || (reading.type && !when && dayNeeded(reading, from, end, wall.facts))) return { ask: { from: from.id, to: end.id, again } };
    try {
      return { seen: await tieUp(on, { from, to: end, reading, when }) };
    } catch (error) {
      return { ask: { from: from.id, to: end.id, again }, error };
    }
  }
  /** File what the box was given: the card where its place was drawn, and its tie. The box is done then. */
  async function makeOne({ id = null, label, attrs }, tie, { kind, at, hand }) {
    const here = wall.mark();
    const type = typeOf(kind);
    landing = true;
    let left = null;
    try {
      made = await wall.together(id ? `Put ${label} on the wall` : `Added ${label}`, async (wall) => {
        const entity = id ? wall.entity(id) ?? { id, type, label, attrs } : await wall.addEntity({ type, label, attrs });
        const [card] = await add(entity, { at, hand, on: wall });
        if (tie) left = await tieNew(wall, card, tie);
        return card;
      });
    } finally {
      landing = false;
    }
    if (left?.error) toast(left.error.message, 'danger');
    // a question asked now takes no letter of the next name
    if (left?.ask) await maker?.rests();
    if (!here()) return 'last';
    wall.pick(...(left?.seen ? ['statement', left.seen] : ['entity', made]));
    if (left?.ask) ask(left.ask.from, left.ask.to, null, left.ask.again);
    return 'last';
  }
  const file = $derived.by(() => {
    if (!making || !coming) return null;
    const as = { kind: making.kind, at: { x: coming.x + coming.w / 2, y: coming.y + coming.h / 2 }, hand: making.hand };
    return (card, tie) => makeOne(card, tie, as);
  });
  async function fileAll(lines, held, tie, onstep) {
    const { at, hand } = making;
    const ids = await addAll(lines, held, tie, { at: hand ? at : null, onstep });
    made = ids[0];
    return 'last';
  }
  function shut() {
    making = null;
    if (!asking) void toMade();
  }
  async function toMade() {
    const id = made;
    made = null;
    // its panel is open by then, and is not to cover it
    await tick();
    if (id && !making) await focusOn(id);
  }

  // -- photos ------------------------------------------------------------------------------

  let photoInput = $state();
  /** What a photo from the computer is for: `{ on, at }`, `on` the card it goes on, else the point it is put at. */
  let photoFor = null;
  const takesPhotos = (id) => Boolean(id && !freeCard(id) && hasImageGallery(wall.entity(id)?.type));
  function askPhoto(on, at = null) {
    photoFor = { on: takesPhotos(on) ? on : null, at };
    photoInput.click();
  }
  function putPhotos(files) {
    const { on, at } = photoFor;
    void doing(() => (on ? addPictures(wall, on, { files }) : bringFiles(files, at ?? middle())));
  }

  // -- the hand ----------------------------------------------------------------------------

  let escape = null;
  /** Follow one press to its end: `move(point, event)`, `up(point, moved, event)`, `cancel()`. */
  function track(event, { move, up, cancel }) {
    const { pointerId, clientX, clientY } = event;
    let moved = false;
    const at = (e) => camera.toWorld(e.clientX, e.clientY);
    const stop = () => {
      window.removeEventListener('pointermove', onmove);
      window.removeEventListener('pointerup', onup);
      window.removeEventListener('pointercancel', oncancel);
      escape = null;
    };
    const onmove = (e) => {
      if (e.pointerId !== pointerId) return;
      moved ||= Math.hypot(e.clientX - clientX, e.clientY - clientY) >= CLICK_SLOP;
      if (moved) move(at(e), e);
    };
    const onup = (e) => {
      if (e.pointerId !== pointerId) return;
      stop();
      up(at(e), moved, e);
    };
    const oncancel = (e) => {
      if (e.pointerId !== pointerId) return;
      stop();
      cancel();
    };
    window.addEventListener('pointermove', onmove);
    window.addEventListener('pointerup', onup);
    window.addEventListener('pointercancel', oncancel);
    escape = () => { stop(); cancel(); };
  }

  let guides = $state.raw([]);
  /** Drag cards, all by the same move, caught by the lines of the others. Alt lets them go free. */
  function drag(event, ids, onclick) {
    const start = camera.toWorld(event.clientX, event.clientY);
    const from = new Map(ids.filter((id) => boxes.has(id)).map((id) => [id, boxes.get(id)]));
    const whole = around([...from.values()]);
    let release = null;
    let others = [];
    const back = () => {
      held = new Set();
      guides = [];
      release?.();
    };
    track(event, {
      move(point, e) {
        if (!release) {
          // the facts wait: a scene read now would put the card back under the hand
          release = wall.hold();
          held = new Set(from.keys());
          others = shown.filter((box) => !from.has(box.id));
        }
        const by = { x: point.x - start.x, y: point.y - start.y };
        const caught = e.altKey ? { dx: 0, dy: 0, guides: [] } : snap({ ...whole, x: whole.x + by.x, y: whole.y + by.y }, others, 7 / camera.k);
        guides = caught.guides;
        places.carry([...from].map(([id, one]) => [id, { x: one.x + by.x + caught.dx, y: one.y + by.y + caught.dy }]));
      },
      up(point, moved) {
        if (!moved) return onclick();
        const spots = new Map([...from.keys()].map((id) => [id, places.of(id)]));
        const kept = frames;
        void wall.edit(`Moved ${from.size > 1 ? `${from.size} cards` : nameOf([...from.keys()][0]) || 'a note'}`, (next) => {
          moveTo(next, spots);
          regroup(next, kept);
        });
        back();
      },
      cancel() {
        places.settle(new Map(cards.map((card) => [card.id, { x: card.x, y: card.y }])));
        back();
      },
    });
  }

  function pressCard(event, id) {
    if (event.button !== 0 || editing === id) return;
    event.stopPropagation();
    // its small buttons are pressed, not dragged
    if (event.target.closest('.acts button')) return;
    if (way && !way.to) return reach(id);
    if (pulling?.sticky) return finish(camera.toWorld(event.clientX, event.clientY));
    const more = event.shiftKey || event.ctrlKey || event.metaKey;
    drag(event, !more && many.includes(id) ? [...many] : [id], () => (making && !making.list ? aimAt({ by: id }) : pickCard(id, more)));
  }
  function pickCard(id, more = false) {
    if (more) {
      const now = new Set(many.length ? many : sel?.kind === 'entity' || sel?.kind === 'free' ? [sel.id] : []);
      if (!now.delete(id)) now.add(id);
      pickAll([...now]);
    } else wall.pick(freeCard(id) ? 'free' : 'entity', id);
  }
  function pickAll(ids) {
    if (ids.length === 1) pickCard(ids[0]);
    else wall.pickMany(ids);
  }
  function clear() {
    wall.pick(null);
    if (many.length) wall.pickMany([]);
  }

  /** The frame drawn with Shift held, in world units. */
  let lasso = $state.raw(null);
  function pressGround(event) {
    if (event.button > 1) return;
    if (pulling?.sticky) return finish(camera.toWorld(event.clientX, event.clientY));
    const onclick = making && !making.list ? (e) => aimAt({ at: camera.toWorld(e.clientX, e.clientY), hand: true }) : clear;
    if (event.button || !event.shiftKey) return camera.drag(event, { onclick });
    const start = camera.toWorld(event.clientX, event.clientY);
    const before = [...many];
    track(event, {
      move: (point) => (lasso = { x: Math.min(start.x, point.x), y: Math.min(start.y, point.y), w: Math.abs(point.x - start.x), h: Math.abs(point.y - start.y) }),
      up: () => {
        if (lasso) pickAll([...new Set([...before, ...[...boxes.values()].filter((box) => touch(box, lasso)).map((box) => box.id)])]);
        lasso = null;
      },
      cancel: () => (lasso = null),
    });
  }
  /** The card under the pointer: its dots are drawn, and no other's. */
  let hovered = $state(null);
  function hover(event) {
    if (event.pointerType !== 'touch') hovered = event.target.closest?.('[data-card]')?.dataset.card ?? null;
    if (!pulling?.sticky) return;
    const at = camera.toWorld(event.clientX, event.clientY);
    pulling = { ...pulling, at, over: cardUnder(at)?.id ?? null };
  }

  // -- groups ------------------------------------------------------------------------------

  async function group(ids) {
    let id;
    await wall.edit(`Grouped ${ids.length} cards`, (next) => { id = groupUp(next, ids); });
    wall.pickMany([]);
    void rename(id);
  }
  function rename(id) {
    naming = { id, text: people.groups.find((one) => one.id === id)?.name ?? '' };
  }
  function named() {
    const now = naming;
    naming = null;
    const text = now?.text.trim();
    if (text) editGroup('Named a group', now.id, (one) => { one.name = text; });
  }
  const editGroup = (label, id, change) => wall.edit(label, (next) => { const one = next.people.groups.find((it) => it.id === id); if (one) change(one); });
  const leave = (id) => wall.edit('Took a card out of its group', (next) => {
    for (const one of next.people.groups) one.of = one.of.filter((it) => it !== id);
    next.people.groups = next.people.groups.filter((one) => one.of.length);
  });
  const ungroup = (id) => wall.edit('Took a group apart', (next) => { next.people.groups = next.people.groups.filter((one) => one.id !== id); });

  // -- menus -------------------------------------------------------------------------------

  // the last two of every menu, in this order: what leaves the wall, then what leaves the case
  const OFF = { label: 'Take off this wall', icon: 'eyeOff', keys: shortcut('Del'), title: 'It stays in the case, and on your other walls' };
  const GONE = { label: 'Delete from the case', icon: 'trash', danger: true, title: 'It leaves the case, and every wall it is on' };
  /** The cards asked to be deleted from the case: `{ ids, name }`, `busy` once it is on its way. */
  let deleting = $state.raw(null);
  const askDelete = (ids) => (deleting = { ids, name: ids.length > 1 ? `${ids.length} cards` : nameOf(ids[0]) });
  async function destroy() {
    const { ids, name } = deleting;
    deleting = { ...deleting, busy: true };
    await doing(async () => {
      clear();
      await wall.drop(ids, `Deleted ${name}`);
      toast(ids.length > 1 ? `Deleted ${name}. Undo brings them back.` : `Deleted “${name}”. Undo brings it back.`, 'info');
    });
    deleting = null;
  }
  /** What a card can be instead, once filed as the wrong thing. The case refuses what would lose a tie, and says which. */
  const kindsFor = (entity) => (entityTypes().find((one) => one.type === entity?.type)?.retypable ? entityTypes().filter((one) => one.retypable && one.type !== entity.type && TAKES.includes(one.type)) : []);
  function openKinds(at, entity) {
    menu = { at, title: `${nameOf(entity.id)} is…`, items: kindsFor(entity).map((one) => ({ label: one.label, icon: typeIcon(one.type), title: one.hint, run: () => void doing(() => wall.patchEntity(entity.id, { type: one.type })) })) };
  }
  /** Where the last menu was opened, for the one it leads to. */
  let menuAt = null;
  function openMenu(event, title, items) {
    event.preventDefault();
    event.stopPropagation();
    // from the keyboard there is no pointer: the menu opens at what holds the focus
    const box = event.currentTarget.getBoundingClientRect();
    menuAt = event.clientX || event.clientY ? { x: event.clientX, y: event.clientY } : { x: box.left + 12, y: box.top + 12 };
    menu = { at: menuAt, title, items };
  }
  function cardMenu(event, id) {
    if (many.length > 1 && many.includes(id)) {
      return openMenu(event, `${many.length} cards`, [
        { label: 'Group them', icon: 'square', keys: 'G', run: () => void group([...many]) },
        { label: 'Lay them out', icon: 'wand', run: () => void tidyUp() },
        'sep', { ...OFF, run: () => lift([...many]) },
        ...(many.some((one) => !freeCard(one)) ? [{ ...GONE, run: () => askDelete(many.filter((one) => !freeCard(one))) }] : []),
      ]);
    }
    const free = freeCard(id);
    const mine = people.groups.find((one) => one.of.includes(id));
    return openMenu(event, nameOf(id).slice(0, 60) || 'Note', [
      free ? { label: 'Write in it', icon: 'edit', keys: 'Enter', run: () => (editing = id) } : { label: 'Open its card', icon: 'arrowRight', keys: 'Enter', run: () => pickCard(id) },
      { label: 'Add one tied to it', icon: 'plus', keys: '+', run: () => create('person', { by: id }) },
      { label: 'Tie to…', icon: 'link', keys: 'T', run: () => startTie(id) },
      ...(free || cards.length < 3 ? [] : [{ label: 'Way to…', icon: 'graph', keys: 'W', title: 'How it leads to another card, and the weakest tie on the way', run: () => startWay(id) }]),
      ...(outside[id] ? [{ label: `Bring in what it is tied to (${outside[id]})`, icon: 'plus', run: () => openBeyond(id) }] : []),
      ...(mine ? [{ label: `Take out of ${mine.name || 'its group'}`, icon: 'x', run: () => void leave(id) }] : []),
      ...(!free && kindsFor(wall.entity(id)).length ? [{ label: 'Change kind…', icon: 'swap', title: 'Its name, its ties and its place on the wall stay', run: () => openKinds(menuAt, wall.entity(id)) }] : []),
      ...(free?.kind === 'theory' ? ['sep', ...THEORY_STATES.filter((one) => one.id !== (free.state ?? 'open')).map((one) => ({ label: one.act, icon: one.icon, title: one.title, run: () => stand(id, one.id) }))] : []),
      'sep',
      ...(free ? [{ label: 'Delete', icon: 'trash', keys: shortcut('Del'), danger: true, run: () => lift([id]) }]
        : [{ ...OFF, run: () => lift([id]) }, { ...GONE, run: () => askDelete([id]) }]),
    ]);
  }
  function tieMenu(event, tie) {
    if (tie.kind === 'line') {
      return openMenu(event, 'A line of this wall', [
        { label: 'Change it', icon: 'edit', run: () => ask(tie.from, tie.to, tie.id) },
        { label: 'Delete', icon: 'trash', danger: true, run: () => dropLine(tie.id) },
      ]);
    }
    return openMenu(event, `${nameOf(tie.from)} ${tie.words} ${nameOf(tie.to)}`, [
      ...(tie.waiting ? [{ label: 'Keep it', icon: 'check', run: () => doing(() => keep(wall, tie)) }, { label: 'Drop it', icon: 'x', run: () => doing(() => refuse(wall, tie)) }, 'sep'] : []),
      { label: 'Open its card', icon: 'arrowRight', title: 'Since when, how sure, and what it rests on', run: () => wall.pick(tie.kind, tie.id) },
      'sep',
      { ...OFF, run: () => leaveOut(tie) },
      { ...GONE, run: () => doing(() => { const now = tieOf(wall.facts, tie.kind, tie.id); return now && removeTie(wall, now); }) },
    ]);
  }
  const groupMenu = (event, frame) => openMenu(event, frame.name || 'Group', [
    { label: 'Rename', icon: 'edit', run: () => void rename(frame.id) },
    { label: 'Pick its cards', icon: 'check', run: () => pickAll(frame.ids) },
    'sep',
    ...TINTS.filter((tint) => tint.id !== (frame.tint ?? null)).map((tint) => ({ label: tint.label, icon: 'square', run: () => void editGroup('Coloured a group', frame.id, (one) => { one.tint = tint.id; }) })),
    'sep',
    { label: 'Take the group apart', icon: 'x', title: 'Its cards stay where they are', run: () => void ungroup(frame.id) },
  ]);
  function groundMenu(event) {
    const at = event.clientX || event.clientY ? camera.toWorld(event.clientX, event.clientY) : middle();
    openMenu(event, '', [
      ...MAKES.filter((one) => ['person', 'unit', 'organization', 'place'].includes(one.id)).map(({ id, label, icon }) => ({ label: `New ${label.toLowerCase()}`, icon, title: 'Or anything else, from its box', run: () => create(id, { by: picked, at }) })),
      { label: 'New note', icon: 'note', title: 'Only on this wall', run: () => void write('note', { at }) },
      { label: 'New theory', icon: 'bulb', title: 'What may have happened, and what speaks for it or against it', run: () => void write('theory', { at }) },
      { label: 'Paste a list', icon: 'stack', run: () => create('person', { at, list: true }) },
      ...(cards.length ? ['sep',
        { label: 'Lay out the cards', icon: 'wand', run: () => void tidyUp() },
        { label: 'Pick every card', icon: 'check', keys: shortcut('Ctrl+A'), run: () => pickAll([...boxes.keys()]) }] : []),
    ]);
  }
  function leaveOut(tie) {
    const label = 'Left a tie out of the wall';
    clear();
    void wall.edit(label, (next) => { next.people.hidden.push(tie.id); });
    toast('That tie is not drawn on this wall any more. It is still in the case.', 'info', 6000, { label: 'Undo', onClick: wall.undoLast(label) });
  }
  function dropLine(id) {
    clear();
    void wall.edit('Deleted a line', (next) => { next.people.lines = next.people.lines.filter((line) => line.id !== id); });
  }
  function openBeyond(id) {
    const box = boxes.get(id);
    beyond = { card: { id, name: nameOf(id) }, at: onPage({ x: box.x + box.w + 6, y: box.y - 8 }) };
  }
  function bring(ids) {
    const by = beyond?.card.id ?? null;
    if (ids.length > 1) beyond = null;
    return doing(() => add(ids, { by }));
  }

  // -- what is dropped or pasted -----------------------------------------------------------

  let dropping = $state(false);
  function dragover(event) {
    if (!carriesEntities(event) && !carriesOutsideFiles(event) && ![...(event.dataTransfer?.types ?? [])].includes('text/plain')) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
    dropping = true;
  }
  function drop(event) {
    event.preventDefault();
    dropping = false;
    const at = camera.toWorld(event.clientX, event.clientY);
    const files = [...(event.dataTransfer?.files ?? [])];
    const { ids, paths } = droppedEntities(event);
    const text = event.dataTransfer?.getData('text/plain') ?? '';
    const here = wall.mark();
    void doing(async () => {
      if (files.length) return bringFiles(files, at);
      if (!ids.length && !paths.length) return fromText(text, { at });
      const list = [...ids, ...(await Promise.all(paths.map((path) => lookupEntity(caseId, 'path', path)))).filter(Boolean)];
      return here() && add(list, { at, hand: list.length === 1 });
    });
  }
  async function bringFiles(files, at, source = '') {
    const here = wall.mark();
    const { filed: landed, failed, duplicates } = await uploadFiles(caseId, files, source);
    for (const one of failed) toast(`${one.name}: ${one.message}`, 'danger');
    if (landed.length && !here()) toast(`${landed.length > 1 ? `${landed.length} files are` : 'The file is'} in the case, and not on the wall, which was left before.`);
    else if (landed.length) await add(landed.filter(Boolean), { at, hand: landed.length === 1 });
    if (duplicates) toast(duplicates > 1 ? `${duplicates} of these files are already in the case. Find them by name.` : 'That file is already in the case. Find it by name.');
  }
  $effect(() => {
    if (uiState.tool !== 'wall') return;
    return listenForPaste((payload) => {
      if (payload.kind === 'image') void doing(() => bringFiles([payload.file], middle(), payload.sourceUrl));
      else fromText(payload.text ?? payload.url, { by: picked });
    });
  });

  // -- keys --------------------------------------------------------------------------------

  /** The card Tab reaches: the last one focused, else the first. */
  let stop = $state(null);
  const stopId = $derived(boxes.has(stop) ? stop : (cards[0]?.id ?? null));
  async function focusOn(id) {
    stop = id;
    if (boxes.has(id)) camera.reveal(boxes.get(id));
    await tick();
    host?.querySelector(`[data-card="${id}"]`)?.focus({ preventScroll: true });
  }
  const WAYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

  function giveUp() {
    if (escape) escape();
    else if (making) maker?.leave();
    else if (stands) stands = null;
    else if (pulling) pulling = null;
    else if (way) way = null;
    else if (many.length || sel) clear();
    else return false;
    return true;
  }
  function nudge(ids, [dx, dy]) {
    const spots = new Map(ids.map((id) => boxes.get(id)).filter(Boolean).map((box) => [box.id, { x: box.card.x + dx * 8, y: box.card.y + dy * 8 }]));
    void wall.edit(ids.length > 1 ? `Moved ${ids.length} cards` : `Moved ${nameOf(ids[0]) || 'a note'}`, (next) => moveTo(next, spots), { gather: `nudge ${ids.join(' ')}` });
  }
  function press(on) {
    if (way && !way.to) reach(on);
    else if (making && !making.list) aimAt({ by: on });
    else if (pulling?.sticky && pulling.from !== on) {
      const { from } = pulling;
      pulling = null;
      ask(from, on);
    } else if (freeCard(on)) editing = on;
    else pickCard(on);
  }
  function onkeydown(event) {
    if (uiState.tool !== 'wall' || event.defaultPrevented || overlayHoldsKeys() || document.querySelector('.float-menu') || fromPlugin(event)) return;
    const target = keyTarget(event);
    if (takesTyping(target)) return;
    if (event.key === 'Escape') {
      if (giveUp()) event.preventDefault();
      return;
    }
    // a panel's own buttons and lists keep their keys, but for how far off the wall is seen
    const zooms = ['0', '=', '-'].includes(event.key) && !event.ctrlKey && !event.metaKey && !event.altKey;
    if (target !== document.body && !host?.contains(target) && !zooms) return;
    const on = target.closest?.('[data-card]')?.dataset.card ?? null;
    const these = many.length ? [...many] : sel?.kind === 'entity' || sel?.kind === 'free' ? [sel.id] : on ? [on] : [];
    const letter = event.key.toLowerCase();
    const take = (go) => {
      event.preventDefault();
      void go();
    };
    if (event.ctrlKey || event.metaKey) {
      if (letter === 'a' && !event.shiftKey && !event.altKey) take(() => pickAll([...boxes.keys()]));
      return;
    }
    if (event.altKey) return;
    const toward = WAYS[event.key];
    const tie = sel && allTies.find((one) => one.id === sel.id);
    if (toward && event.shiftKey && these.length) take(() => nudge(these, toward));
    else if (toward && on) take(() => { const next = nextCard(boxes.get(on), [...boxes.values()], toward); if (next) void focusOn(next.id); });
    else if ((event.key === 'Enter' || event.key === ' ') && on) take(() => press(on));
    else if ((event.key === 'Delete' || event.key === 'Backspace') && these.length) take(() => lift(these));
    else if ((event.key === 'Delete' || event.key === 'Backspace') && tie) take(() => (tie.kind === 'line' ? dropLine(tie.id) : leaveOut(tie)));
    else if (event.key === '+') take(() => create('person', { by: these.length === 1 ? these[0] : null }));
    else if (letter === 't' && these.length === 1) take(() => startTie(these[0]));
    else if (letter === 'w' && these.length === 1 && !freeCard(these[0])) take(() => startWay(these[0]));
    else if (letter === 'g' && many.length > 1) take(() => group([...many]));
    else if (letter === '0' || letter === 'f') take(() => fit());
    else camera.key(event);
  }

  // -- what the room asks of a canvas ------------------------------------------------------

  const LEGEND = [...LEVELS, { value: 0, label: 'Not rated' }];
  const legend = $derived(LEGEND.map(({ value, label }) => ({ value, label, count: allTies.filter((tie) => tie.kind !== 'line' && !tie.waiting && tie.confidence === value).length }))
    .filter((one) => one.count || undrawn.has(one.value)));
  const hidden = $derived(people.hidden.length);

  /** The whole of it as it stands, for a picture. */
  function drawing() {
    const list = [...boxes.values()];
    const lines = [...routes.values()];
    const share = seats(lines, list, ({ tie }) => wordRoom(tie, [tie.words]));
    const zones = frames.map(({ id, x, y, w, h, name, tint }) => ({ id, x, y, w, h, title: name, side: null, tint }));
    return {
      box: around([...list, ...zones], 24),
      zones,
      cards: list.map((box) => ({
        id: box.id, kind: box.kind ? 'free' : box.shape === 'unit' ? 'unit' : box.entity.type, shape: box.shape, x: box.x, y: box.y, w: box.w, h: box.h, folded: false,
        name: nameOf(box.id), under: faces.get(box.id)?.under ?? '',
      })),
      edges: lines.map((route) => {
        const { id, kind, from, to, words, confidence, waiting, disputed, past, side } = route.tie;
        const at = along(route, share.get(route.key) ?? 0.5);
        return { id, kind: kind === 'line' ? 'line' : 'tie', path: route.d, from, to, label: words, lx: at.x, ly: at.y, confidence, waiting, disputed, past, side };
      }),
    };
  }

  /** What the bar puts on the wall. */
  const MAKES = $derived([
    ...[
      { id: 'person', label: 'Person', icon: 'user', title: 'Somebody, named or not yet. Drag it onto the wall to say where (+)' },
      { id: 'unit', label: 'Unit', icon: 'shield', title: 'A brigade, a company, a crew' },
      { id: 'organization', label: 'Organization', icon: typeIcon('organization') ?? 'layers', title: 'A firm, an office, a club' },
      { id: 'place', label: 'Place', icon: 'pin', title: 'An address, a site, coordinates' },
      { id: 'account', label: 'Account', icon: 'at', title: 'A handle on a network' },
      { id: 'phone', label: 'Phone', icon: 'phone', title: 'A number' },
      { id: 'vehicle', label: 'Vehicle', icon: 'car', title: 'By its name or its plate' },
    ].map((one) => ({ ...one, on: making?.kind === one.id && !making.list, drops: true, run: () => createFrom(one.id) })),
    { id: 'photo', label: 'Photo', icon: 'image', title: 'From the computer, on the card picked or on the wall', apart: true, drops: true, run: () => askPhoto(picked) },
    { id: 'note', label: 'Note', icon: 'note', title: 'Only on this wall', drops: true, run: () => write('note') },
  ]);
  /** The card a new one from the bar is over. */
  let aimed = $state(null);
  function aimNew(what, x, y) {
    aimed = null;
    if (!what) return null;
    const over = what === 'note' ? null : cardUnder(camera.toWorld(x, y))?.id;
    if (!over || (what === 'photo' && !takesPhotos(over))) return 'Here';
    aimed = over;
    return `${what === 'photo' ? 'On' : 'Tied to'} ${called(over)}`;
  }
  function putNew(what, x, y) {
    const at = camera.toWorld(x, y);
    const by = cardUnder(at)?.id ?? null;
    if (what === 'note') return write('note', { at });
    if (what === 'photo') return askPhoto(by, at);
    return create(what, by ? { by } : { at });
  }

  untrack(() => oncanvas?.({
    reveal,
    fit: (ids = null) => (ids ? camera.fit(around(ids.map((id) => boxes.get(id)).filter(Boolean), 8)) : fit()),
    drawing,
    /** The part of the wall on screen, for a picture of just that. */
    visible: () => camera.visible(),
    zoom: (factor) => camera.zoomBy(factor),
    add,
    place,
    /** A name typed in the field of the bar that nobody has: its box says what it is. */
    create: (name) => fromText(name, { by: picked }),
    takes: TAKES,
    get makes() { return MAKES; },
    get whom() { return !making && picked ? `Tied to ${called(picked)}` : ''; },
    aim: aimNew,
    put: putNew,
    get tools() {
      return cards.length ? [
        { id: 'tidy', icon: 'wand', name: 'Lay out the cards', title: many.length > 1 ? 'Lay out the cards picked' : 'Lay out the cards by their ties. What you placed yourself stays', run: () => tidyUp() },
        { id: 'theory', icon: 'bulb', name: 'Write a theory', title: 'A theory: draw what speaks for it, and against it', run: () => write('theory') },
      ] : [];
    },
    levels: { less: 'Cards and the lines between them', usual: 'With the words on each line', all: 'And since when each holds' },
    past: true,
    way: startWay,
    /** Whether another card is being asked for: what covers the wall steps aside, for it may cover that one. */
    get asking() { return Boolean(pulling || asking || making || (way && !way.to)); },
    get legend() { return legend.length ? legend : null; },
    get more() {
      return hidden ? [{ label: hidden > 1 ? `Draw the ${hidden} ties left out` : 'Draw the tie left out', icon: 'link', run: () => wall.edit('Drew the ties left out', (next) => { next.people.hidden = []; }) }] : [];
    },
  }));

  onDestroy(() => {
    escape?.();
    places.stop();
    camera.stop();
  });

  const ghost = $derived.by(() => {
    if (drawn && making.by && boxes.has(making.by)) return curve(coreOf(boxes.get(making.by)), coreOf(drawn)).d;
    const from = pulling && boxes.get(pulling.from);
    if (!from) return null;
    const over = pulling.over && pulling.over !== pulling.from ? boxes.get(pulling.over) : null;
    return curve(coreOf(from), over ? coreOf(over) : { ...pulling.at, w: 1, h: 1, round: true }).d;
  });
  const bare = $derived(!Object.keys(people.cards).length && !people.free.length);
  const hint = $derived.by(() => {
    if (way && !way.to) return `Press the card to reach from ${nameOf(way.from)}. Esc gives up.`;
    if (pulling) return pulling.sticky ? 'Press the other card, or the ground for a new one. Esc gives up.' : 'Let go on another card, or on the ground for a new one.';
    if (!cards.length || allTies.length || making || asking) return '';
    return cards.length === 1 ? 'Press + for somebody tied to it, or pull its amber dot onto the wall.' : 'Pull the amber dot of a card onto another to tie them.';
  });
  const quietly = $derived(!near || pulling || making || held.size > 0);
  const inHand = (id) => id === hovered || id === sel?.id || id === stop;
  /** Under a card its + has the place of a dot; a note and a theory have none. */
  const dotsOf = (id) => (quietly || editing === id ? [] : inHand(id) ? (freeCard(id) ? ['t', 'r', 'b', 'l'] : ['t', 'r', 'l']) : teaching ? ['r'] : []);
  const ADDS = [{ where: 'under', label: 'Add', title: 'Add one tied to it' }];

  function written(box, text) {
    editing = null;
    if (text === '' || (text === null && !box.free.text)) lift([box.id]);
    else if (text !== null && text !== box.free.text) {
      void wall.edit(box.kind === 'theory' ? 'Wrote a theory' : 'Wrote a note', (next) => { const one = next.people.free.find((it) => it.id === box.id); if (one) one.text = text; });
    }
  }
  const pickTie = (tie) => (tie.kind === 'line' ? ask(tie.from, tie.to, tie.id) : wall.pick(tie.kind, tie.id));
  const STANDING = { open: 'Reopened a theory', leading: 'Put a theory ahead', dropped: 'Dropped a theory' };
  const stand = (id, state) => void wall.edit(STANDING[state], (next) => { const one = next.people.free.find((it) => it.id === id); if (one) one.state = state; });
  /** A press on the wall takes the keyboard back from a field: the next key is then the wall's, never a letter of a name. */
  function takeKeys(event) {
    stands = null;
    const on = document.activeElement;
    if (on !== event.target && takesTyping(on)) on.blur();
  }
  const quiet = (event) => event.stopPropagation();
  /** A press on something of the wall, left button only: the right one opens its menu. */
  const mine = (event) => event.button || event.stopPropagation();
</script>

<svelte:window {onkeydown} />

<!-- the ground takes the press; every act on it is also in a menu, a button or a key -->
<!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_static_element_interactions -->
<div class="people" class:grabbing={camera.moving && !held.size} class:pulling={Boolean(pulling)} bind:this={host} use:camera.watch role="application" aria-label="People and links"
  onpointerdowncapture={takeKeys} onpointerdown={pressGround} onpointermove={hover} onpointerleave={() => (hovered = null)}
  ondblclick={(event) => { if (!making) create('person', { by: picked, at: camera.toWorld(event.clientX, event.clientY) }); }}
  oncontextmenu={groundMenu} ondragover={dragover} ondragleave={(event) => { if (leftZone(event)) dropping = false; }} ondrop={drop}
  onscroll={() => host.scrollTo(0, 0)}>
  <div class="world" class:moving={camera.moving} class:tight={fine > 1.25} class:far={fine > 1.6} style:transform={camera.transform} style:--fine={fine}>
    {#each frames as frame (frame.id)}
      <div class="group" class:joins={frame.joins} style:transform="translate({frame.x}px, {frame.y}px)" style:width="{frame.w}px" style:height="{frame.h}px"
        style:--tint={frame.tint ? `var(--graph-${frame.tint})` : 'var(--text-3)'}>
        <div class="group-name">
          {#if naming?.id === frame.id}
            <span use:holdsKeys><input bind:value={naming.text} maxlength="200" aria-label="Name of the group" onpointerdown={quiet} ondblclick={quiet} onblur={named}
              onkeydown={(event) => { event.stopPropagation(); if (event.key === 'Enter') named(); if (event.key === 'Escape') naming = null; }} /></span>
          {:else}
            <button type="button" title="Drag it to move the group, press it to rename" oncontextmenu={(event) => groupMenu(event, frame)} ondblclick={quiet}
              onpointerdown={(event) => { if (event.button) return; event.stopPropagation(); drag(event, frame.ids, () => void rename(frame.id)); }}
              onkeydown={(event) => { if (event.key === 'Enter') { event.preventDefault(); void rename(frame.id); } }}><span dir="auto">{frame.name || 'Group'}</span></button>
          {/if}
        </div>
      </div>
    {/each}

    <svg class="ties" class:dimmed={lit} width="1" height="1" aria-hidden="true">
      {#each shownRoutes as route (route.key)}
        {@const { tie } = route}
        <g class="tie sure{tie.confidence ?? 0}" class:waiting={tie.waiting} class:own={tie.kind === 'line'} class:pro={tie.side > 0} class:con={tie.side < 0} class:past={tie.past} class:seen={tie.seen}
          class:lit={lit?.ties.has(tie.key)} class:picked={sel?.id === tie.id} class:touched={sel && (tie.from === sel.id || tie.to === sel.id)}>
          <path class="line" d={route.d} />
          {#if !tie.both && near}<path class="head" d="M-8 -4.2L0 0L-8 4.2" transform="translate({route.q.x} {route.q.y}) rotate({route.angle}) scale({Math.min(fine, 1.6)})" />{/if}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
          <path class="hit" d={route.d} onpointerdown={mine} ondblclick={quiet} onclick={() => pickTie(tie)} oncontextmenu={(event) => tieMenu(event, tie)} />
        </g>
      {/each}
      {#if ghost}<path class="ghost" d={ghost} />{/if}
      {#each guides as guide (guide.axis)}
        <path class="guide" d={guide.axis === 'x' ? `M${guide.at} ${guide.from}V${guide.to}` : `M${guide.from} ${guide.at}H${guide.to}`} />
      {/each}
    </svg>

    {#each shown as box (box.id)}
      {@const face = faces.get(box.id)}
      {@const picked = sel?.id === box.id || many.includes(box.id)}
      <div class="card-at {box.shape} {box.free?.state ?? ''}" class:picked class:held={held.has(box.id)} class:over={(pulling?.over === box.id && pulling.from !== box.id) || aimed === box.id || making?.by === box.id} class:source={pulling?.from === box.id}
        class:waiting={box.entity?.status === 'suggested'} class:ended={face?.ended} class:fresh={fresh.has(box.id)} class:dim={lit && !lit.cards.has(box.id)} class:source-of-way={way?.from === box.id && !way.to}
        style:transform="translate({box.x}px, {box.y}px)" style:width="{box.w}px" style:height="{box.h}px" style:--family={face?.family}
        role="button" tabindex={box.id === stopId ? 0 : -1} data-card={box.id} data-box={box.id} aria-pressed={picked}
        aria-label={face ? `${face.name}, ${entityLabel(box.entity.type)}${face.under ? `, ${face.under}` : ''}` : `${box.kind === 'theory' ? 'Theory' : 'Note'}: ${box.free.text}`}
        onfocus={() => (stop = box.id)} onpointerdown={(event) => pressCard(event, box.id)} oncontextmenu={(event) => cardMenu(event, box.id)}
        ondblclick={(event) => { event.stopPropagation(); if (box.kind) editing = box.id; }}>
        <div class="skin">
          {#if box.kind}
            <Note free={box.free} weight={weighed(box.id, people.lines)} editing={editing === box.id} ondone={(text) => written(box, text)} onstate={(event) => cardMenu(event, box.id)} />
          {:else}
            <Card shape={box.shape} entity={box.entity} name={face.name} under={face.under} side={face.side} ended={face.ended} />
          {/if}
        </div>
        {#if outside[box.id] && near}
          <button type="button" class="beyond" tabindex="-1" title="Tied to {outside[box.id]} not on this wall: bring them in" aria-label="Tied to {outside[box.id]} not on this wall"
            onpointerdown={quiet} ondblclick={quiet} onclick={() => openBeyond(box.id)}>+{outside[box.id]}</button>
        {/if}
        {#if !box.kind && !quietly && inHand(box.id)}
          <CardActs name={face.name} adds={ADDS} picked={sel?.id === box.id} onadd={() => create('person', { by: box.id })} onedit={() => pickCard(box.id)} onmenu={(event) => cardMenu(event, box.id)} />
        {/if}
        {#each dotsOf(box.id) as side (side)}<span class="dot {side}" aria-hidden="true" title="Pull onto another card to tie them" onpointerdown={(event) => pull(event, box.id)}></span>{/each}
      </div>
    {/each}

    {#each tags as { route, x, y } (route.key)}
      {@const { tie } = route}
      <div class="tag sure{tie.confidence ?? 0}" class:two={linesOf(tie.words).length > 1} class:waiting={tie.waiting} class:own={tie.kind === 'line'} class:pro={tie.side > 0} class:con={tie.side < 0} class:past={tie.past} class:dim={lit && !lit.ties.has(tie.key)}
        class:picked={sel?.id === tie.id} style:transform="translate({x}px, {y}px) translate(-50%, -50%)">
        <button type="button" class="words" tabindex="-1" aria-label="{nameOf(tie.from)} {tie.words} {nameOf(tie.to)}" title={tie.seen ? 'Seen there once: it says nothing of the day after' : tie.past ? 'Over by this day' : tie.disputed ? 'Another statement says otherwise' : undefined}
          onpointerdown={mine} ondblclick={quiet} oncontextmenu={(event) => tieMenu(event, tie)} onclick={() => pickTie(tie)}>
          {#if tie.disputed}<Icon name="alert" size={11} />{/if}
          <span class="said" dir="auto">{#each linesOf(tie.words) as line, i (i)}{#if i}{' '}<br />{/if}{line}{/each}</span>
          {#if tie.confidence > 0 && !tie.waiting}<span class="dots" aria-hidden="true">{#each [1, 2, 3] as step (step)}<i class:on={tie.confidence >= step}></i>{/each}</span>{/if}
        </button>
        {#if tie.waiting}
          <button type="button" class="keep" title="Keep this proposal" aria-label="Keep" onpointerdown={quiet} ondblclick={quiet} onclick={() => doing(() => keep(wall, tie))}><Icon name="check" size={12} /></button>
          <button type="button" class="refuse" title="Drop this proposal" aria-label="Drop" onpointerdown={quiet} ondblclick={quiet} onclick={() => doing(() => refuse(wall, tie))}><Icon name="x" size={12} /></button>
        {/if}
      </div>
    {/each}
    {#if drawn}
      <div class="coming {drawn.shape}" style:transform="translate({drawn.x}px, {drawn.y}px)" style:width="{drawn.w}px" style:height="{drawn.h}px" style:--family={familyColour(drawn.entity.type)} aria-hidden="true">
        <div class="skin"><Card shape={drawn.shape} entity={drawn.entity} name={drawn.entity.label || `New ${making.kind === 'unit' ? 'unit' : entityLabel(making.kind).toLowerCase()}`} /></div>
      </div>
    {/if}
    {#if lasso}<div class="lasso" style:transform="translate({lasso.x}px, {lasso.y}px)" style:width="{lasso.w}px" style:height="{lasso.h}px"></div>{/if}
  </div>

  {#if dropping}<div class="dropping" aria-hidden="true"></div>{/if}
</div>

{#if bare && !making}
  <EmptyWall title="Who is this wall about?" words="Put one card down, then what it is tied to." starts={[
    { id: 'person', label: 'Create a person', icon: 'plus', run: () => create('person') },
    ...(holds > 1 ? [{ id: 'case', label: laying ? 'Laying them out…' : `Lay out the ${holds} people and units of the case`, icon: 'wand', busy: laying, run: layOut }] : []),
    { id: 'list', label: 'Paste a list', icon: 'stack', run: () => create('person', { list: true }) },
  ]} />
{:else if stands}
  <div class="foot" data-over="bottom" role="status" aria-label="Why nothing was laid out">
    <span>{stands.why}</span>
    {#if stands.rest}<button type="button" class="btn btn-sm btn-primary" title="Those you placed too. Undo puts them back" onclick={() => tidyUp({ whole: true })}><Icon name="wand" size={13} />Lay them all out</button>{/if}
    <button type="button" class="none" title="Leave them as they are (Esc)" aria-label="Leave them as they are" onclick={() => (stands = null)}><Icon name="x" size={14} /></button>
  </div>
{:else if way?.to}
  <WayStrip from={nameOf(way.from)} to={nameOf(way.to)} {steps} {nameOf} onshow={reveal} onpick={pickTie} onclose={() => (way = null)} />
{:else if many.length > 1}
  <div class="foot" data-over="bottom" role="toolbar" aria-label="The cards picked">
    <span>{many.length} picked</span>
    <button type="button" class="btn btn-sm" title="Frame them under a name (G)" onclick={() => group([...many])}><Icon name="square" size={13} />Group</button>
    <button type="button" class="btn btn-sm" title="Lay them out by their ties" onclick={() => tidyUp()}><Icon name="wand" size={13} />Lay out</button>
    <button type="button" class="btn btn-sm" title="They stay in the case ({shortcut('Del')})" onclick={() => lift([...many])}><Icon name="eyeOff" size={13} />Take off this wall</button>
    <button type="button" class="none" title="Pick nothing (Esc)" aria-label="Pick nothing" onclick={clear}><Icon name="x" size={14} /></button>
  </div>
{:else if hint}
  <p class="foot hint" role="status">{hint}</p>
{/if}

{#if making}
  {#key making.turn}
    <AddCard bind:this={maker} bind:name={nameTyped} {wall} kind={making.kind} to={making.by && boxes.has(making.by) ? endOf(making.by) : null} {beside} list={making.list} pressable={cards.length > 0}
      here={() => Object.keys(people.cards)} onshow={(id) => { wall.pick('entity', id); reveal(id); }} onkind={(kind) => (making = { ...making, kind })} onadd={file} onlist={fileAll}
      onfree={() => aimAt({ by: null })} onclose={shut} />
  {/key}
{/if}
<input bind:this={photoInput} type="file" accept="image/*" multiple hidden aria-label="A photo from the computer" onchange={(event) => { const files = [...event.currentTarget.files]; event.currentTarget.value = ''; if (files.length) putPhotos(files); }} />
{#if asking}{#key asking}<TieWords from={asking.from} to={asking.to} ties={asking.ties} at={asking.at} again={asking.again ?? null} day={spec.day ?? ''} needs={(reading) => dayNeeded(reading, asking.from, asking.to, wall.facts)}
  onpick={answer} onsame={asking.line ? null : askSame} onclose={letGo} />{/key}{/if}
{#if same}<MergeSubjects {caseId} entity={same.entity} initialOther={same.other} onclose={() => (same = null)} onmerged={madeOne} />{/if}
{#if beyond}<Around {caseId} card={beyond.card} at={beyond.at} onWall={new Set(Object.keys(people.cards))} onbring={bring} onclose={() => (beyond = null)} />{/if}
<ContextMenu {menu} label="Wall" onclose={() => (menu = null)} />
{#if deleting}
  <ConfirmDialog title={deleting.ids.length > 1 ? `Delete ${deleting.name}?` : `Delete “${deleting.name}”?`} message={deleting.ids.length > 1 ? 'They leave the case, and every wall they are on.' : 'It leaves the case, and every wall it is on.'}
    restorable={RESTORABLE} impact={{ caseId, ids: deleting.ids }} confirmLabel="Delete" tone="danger" busy={Boolean(deleting.busy)} onconfirm={destroy} oncancel={() => (deleting = null)} />
{/if}

<style>
  .people {
    position: absolute;
    inset: 0;
    overflow: hidden;
    outline: none;
    user-select: none;
    touch-action: none;
    cursor: grab;
  }
  .people.grabbing {
    cursor: grabbing;
  }
  .people.pulling {
    cursor: crosshair;
  }
  .world {
    position: absolute;
    top: 0;
    left: 0;
    width: 0;
    height: 0;
    transform-origin: 0 0;
  }
  /* on a layer of its own while it moves, drawn sharp again once it stops */
  .world.moving {
    will-change: transform;
  }

  /* from here the small buttons of a card would hide who it is: its menu is under the right button */
  .world.tight :global(.acts .tools) {
    display: none;
  }
  /* from here only the names are worth their room */
  .world.far :global(.words small) {
    display: none;
  }

  /* -- groups -- */
  .group {
    position: absolute;
    border: 1px solid color-mix(in srgb, var(--tint) 45%, transparent);
    border-radius: var(--r-lg);
    background: color-mix(in srgb, var(--tint) 7%, transparent);
    pointer-events: none;
  }
  .group.joins {
    border-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 8%, transparent);
  }
  .group-name {
    position: absolute;
    top: calc(-12px * min(var(--fine), 1.6));
    left: 12px;
    max-width: calc(100% - 24px);
    pointer-events: auto;
  }
  .group-name button,
  .group-name input {
    height: calc(23px * min(var(--fine), 1.6));
    max-width: 100%;
    padding: 0 9px;
    border: 1px solid color-mix(in srgb, var(--tint) 45%, var(--bg-1));
    border-radius: 99px;
    background: var(--bg-1);
    color: var(--text-2);
    font-size: calc(11.5px * min(var(--fine), 1.6));
    font-weight: 600;
  }
  .group-name button {
    cursor: grab;
  }
  .group-name span {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .group-name button:hover {
    border-color: var(--tint);
    color: var(--text-1);
  }
  .group-name input {
    width: 170px;
    border-color: var(--accent);
    outline: none;
    color: var(--text-1);
    user-select: text;
  }

  /* -- ties -- */
  .ties {
    position: absolute;
    overflow: visible;
    pointer-events: none;
  }
  .ties path {
    fill: none;
  }
  .tie {
    --ink: color-mix(in srgb, var(--text-1) 62%, var(--bg-0));
  }
  .line,
  .head {
    stroke: var(--ink);
    stroke-width: calc(1.6px * var(--fine));
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .sure3 {
    --ink: color-mix(in srgb, var(--text-1) 82%, var(--bg-0));
  }
  .sure3 .line {
    stroke-width: calc(2.5px * var(--fine));
  }
  .sure1 .line {
    stroke-dasharray: 6 5;
  }
  .sure-1 {
    --ink: var(--danger);
  }
  .sure-1 .line {
    stroke-dasharray: 5 6;
  }
  .tie.waiting {
    --ink: var(--accent);
  }
  .tie.waiting .line {
    stroke-dasharray: 2 6;
    stroke-width: calc(2.2px * var(--fine));
  }
  .tie.own {
    --ink: var(--text-3);
  }
  .tie.own .line {
    stroke-dasharray: 1 5;
    stroke-width: calc(2.2px * var(--fine));
  }
  .tie.pro {
    --ink: var(--ok);
  }
  .tie.con {
    --ink: var(--danger);
  }
  .tie.past {
    opacity: 0.42;
  }
  /* seen there once: thin, and dotted */
  .tie.seen .line {
    stroke-width: calc(1.5px * var(--fine));
    stroke-dasharray: 0.5 4.5;
  }
  .tie.seen.past {
    opacity: 0.75;
  }
  .dimmed .tie:not(.lit) {
    opacity: 0.16;
  }
  .tie.lit {
    --ink: var(--accent);
    opacity: 1;
  }
  .tie.lit .line {
    stroke-width: calc(3px * var(--fine));
  }
  .tie.touched {
    --ink: var(--text-1);
  }
  .tie.picked {
    --ink: var(--accent);
  }
  .tie.picked .line,
  .tie:hover .line {
    stroke-width: calc(3px * var(--fine));
  }
  .ties .hit {
    stroke: transparent;
    stroke-width: 16;
    pointer-events: stroke;
    cursor: pointer;
  }
  .ghost {
    stroke: var(--accent);
    stroke-dasharray: 7 6;
    stroke-linecap: round;
    stroke-width: 2.2;
  }
  .guide {
    stroke: var(--accent);
    stroke-width: 1;
    vector-effect: non-scaling-stroke;
    opacity: 0.75;
  }

  /* -- the words on a tie -- */
  .tag {
    position: absolute;
    top: 0;
    left: 0;
    display: flex;
    align-items: center;
    height: calc(22px * min(var(--fine), 1.6));
    border: calc(1px * var(--fine)) solid var(--border-strong);
    border-radius: 99px;
    background: var(--bg-1);
    color: var(--text-1);
    font-size: calc(11px * min(var(--fine), 1.6));
    white-space: nowrap;
  }
  .tag button {
    display: inline-flex;
    align-items: center;
    height: 100%;
    color: inherit;
    cursor: pointer;
  }
  .tag.two {
    height: calc(35px * min(var(--fine), 1.6));
    line-height: 1.2;
    text-align: center;
  }
  .words {
    gap: 6px;
    max-width: calc(290px * min(var(--fine), 1.6));
    padding: 0 9px;
  }
  .said {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .words :global(svg) {
    flex: none;
    color: var(--accent);
  }
  .tag:hover {
    border-color: var(--text-3);
  }
  .tag.picked {
    border-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 16%, var(--bg-1));
  }
  .tag.sure-1 .said {
    color: var(--danger);
    text-decoration: line-through;
  }
  .tag.waiting {
    border-color: color-mix(in srgb, var(--accent) 60%, var(--border));
    border-style: dashed;
  }
  .tag.own {
    border-style: dashed;
    color: var(--text-2);
  }
  .tag.pro {
    color: var(--ok);
  }
  .tag.con {
    color: var(--danger);
  }
  .tag.past {
    border-color: var(--border);
    color: var(--text-3);
  }
  .tag.dim,
  .card-at.dim {
    opacity: 0.22;
  }
  .dots {
    display: inline-flex;
    gap: 2px;
  }
  .dots i {
    width: calc(4.5px * min(var(--fine), 1.6));
    height: calc(4.5px * min(var(--fine), 1.6));
    border-radius: 50%;
    box-shadow: inset 0 0 0 calc(1px * var(--fine)) var(--text-3);
  }
  .dots i.on {
    background: var(--text-1);
    box-shadow: none;
  }
  .tag .keep,
  .tag .refuse {
    justify-content: center;
    width: 22px;
    border-left: 1px solid var(--border);
    color: var(--text-2);
  }
  .tag .keep:hover {
    color: var(--ok);
  }
  .tag .refuse:hover {
    color: var(--danger);
  }

  /* -- cards -- */
  .card-at {
    position: absolute;
    top: 0;
    left: 0;
    border-radius: 7px;
    outline: none;
    cursor: pointer;
  }
  .account,
  .chip {
    border-radius: 99px;
  }
  .skin {
    position: relative;
    width: 100%;
    height: 100%;
    border-radius: inherit;
    box-shadow: 0 0 0 calc(1px * var(--fine)) var(--border-strong), 0 2px 7px rgba(0, 0, 0, 0.28);
    transition: box-shadow var(--motion-hover) var(--ease);
  }
  .card-at:hover .skin {
    box-shadow: 0 0 0 calc(1px * var(--fine)) var(--text-3), 0 3px 10px rgba(0, 0, 0, 0.32);
  }
  .card-at.theory.leading .skin {
    box-shadow: 0 0 0 2.5px var(--accent), 0 2px 9px rgba(0, 0, 0, 0.3);
  }
  .theory .skin,
  .theory:hover .skin {
    box-shadow: 0 0 0 1.5px color-mix(in srgb, var(--accent) 70%, var(--bg-1)), 0 2px 7px rgba(0, 0, 0, 0.28);
  }
  .note .skin,
  .note:hover .skin {
    border-radius: 2px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
    transform: rotate(-0.7deg);
  }
  .place .skin,
  .place:hover .skin {
    box-shadow: none;
  }
  .card-at.waiting .skin {
    box-shadow: none;
    outline: 1.5px dashed var(--accent);
    outline-offset: 1px;
  }
  .card-at.ended .skin {
    opacity: 0.62;
  }
  .card-at:focus-visible .skin,
  .card-at.source .skin,
  .card-at.source-of-way .skin {
    box-shadow: 0 0 0 calc(2px * var(--fine)) var(--bg-0), 0 0 0 calc(4px * var(--fine)) color-mix(in srgb, var(--accent) 65%, transparent);
  }
  .card-at.picked .skin,
  .card-at.over .skin {
    box-shadow: 0 0 0 calc(2.5px * var(--fine)) var(--accent), 0 4px 16px rgba(0, 0, 0, 0.35);
  }
  /* what is under another card is reached by pointing at it, and the words stay above both */
  .card-at:hover,
  .card-at:focus-visible,
  .card-at.picked,
  .tag {
    z-index: 1;
  }
  .card-at.held {
    z-index: 2;
    cursor: grabbing;
  }
  .card-at.held .skin {
    box-shadow: 0 0 0 2px var(--accent), 0 14px 32px rgba(0, 0, 0, 0.42);
  }
  /* the card to come, where it will stand */
  .coming {
    position: absolute;
    z-index: 1;
    top: 0;
    left: 0;
    border-radius: 7px;
    opacity: 0.8;
    pointer-events: none;
  }
  .coming .skin,
  .coming.place .skin {
    outline: 1.5px dashed var(--accent);
    outline-offset: 3px;
    box-shadow: none;
  }
  .card-at.fresh .skin {
    animation: land 0.24s var(--ease-out);
  }
  @keyframes land {
    from { opacity: 0; transform: scale(0.9); }
  }
  @media (prefers-reduced-motion: reduce) {
    .card-at.fresh .skin { animation: none; }
  }
  .beyond {
    position: absolute;
    z-index: 4;
    top: -9px;
    right: -9px;
    transform: scale(min(var(--fine), 1.6));
    transform-origin: 70% 60%;
    min-width: 24px;
    height: 19px;
    padding: 0 6px;
    border: 1px solid var(--border-strong);
    border-radius: 99px;
    background: var(--bg-1);
    color: var(--text-2);
    font-size: 10.5px;
    font-weight: 650;
    font-variant-numeric: tabular-nums;
    cursor: pointer;
  }
  .beyond:hover {
    border-color: var(--accent);
    color: var(--accent);
  }
  /* a dot on each edge: small to see, large to catch */
  .dot {
    position: absolute;
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    transform: scale(min(var(--fine), 1.6));
    cursor: crosshair;
  }
  .dot::after {
    content: '';
    width: 11px;
    height: 11px;
    border: 2px solid var(--bg-0);
    border-radius: 50%;
    background: var(--accent);
    transition: transform var(--motion-hover) var(--ease);
  }
  .dot:hover::after {
    transform: scale(1.35);
  }
  .t { top: -13px; left: calc(50% - 13px); }
  .r { top: calc(50% - 13px); right: -13px; }
  .b { bottom: -13px; left: calc(50% - 13px); }
  .l { top: calc(50% - 13px); left: -13px; }
  .place .r { top: 33px; right: 5px; }
  .place .l { top: 33px; left: 5px; }
  .place .b { bottom: 33px; }

  .lasso {
    position: absolute;
    border: 1px solid var(--accent);
    background: var(--accent-soft);
  }
  .dropping {
    position: absolute;
    inset: 8px;
    border: 2px dashed var(--accent);
    border-radius: var(--r-lg);
    background: color-mix(in srgb, var(--accent) 5%, transparent);
    pointer-events: none;
  }
  .foot {
    position: absolute;
    z-index: 20;
    bottom: 14px;
    left: 50%;
    display: flex;
    align-items: center;
    gap: 6px;
    max-width: calc(100% - 140px);
    margin: 0;
    padding: 6px 7px 6px 13px;
    transform: translateX(-50%);
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 94%, transparent);
    box-shadow: var(--shadow-1);
    color: var(--text-2);
    font-size: var(--fs-sm);
    white-space: nowrap;
  }
  .foot > span {
    margin-right: 4px;
    font-variant-numeric: tabular-nums;
  }
  .foot.hint {
    padding: 8px 14px;
    pointer-events: none;
    white-space: normal;
  }
  .none {
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    border-radius: var(--r-sm);
    color: var(--text-3);
    cursor: pointer;
  }
  .none:hover {
    background: var(--bg-3);
    color: var(--text-1);
  }
</style>
