/**
 * The open wall: its layout, the part of the case it shows, the day it is read at, and what
 * was last done to it.
 *
 * Two kinds of change, one Undo. `edit` changes the layout, which this wall owns and saves by
 * itself a moment later. The acts under "the case" write facts through the routes every other
 * tool uses, then read the scene again: a tie drawn here is the case's, on every wall and in
 * the Graph. Both push how to take themselves back, and an act that fails leaves nothing.
 *
 * The same wall may be open twice, or be saved by a program. A save it refuses as out of date
 * reads the wall again, does here again what was done here (`specMerge.js`) and saves the two
 * together. One changed by a program while nothing waits to be saved here is read again at once
 * (`catchUp`). A wall deleted meanwhile is `gone`: what it held stays on screen, to be kept as a
 * new one or let go.
 *
 * A program puts a card on a wall with no place. It gets one, by its ties, once the case has been
 * read for it (`seat`), and is saved there.
 *
 * A wall opens on something: never kept in a reading that has nothing while another has cards
 * (`shownIn`), and one left with nothing on it at all goes (`dropBare`).
 *
 * A wall is left whole (`ready`): an act of several steps stops at its next one and says what it
 * filed, what was changed is saved, and one that cannot be saved stays open. So a step never lands
 * on the wall or in the case opened since. What waits for something else than the case, a drawing
 * or a file sent, asks `mark` whether its wall is still the one open.
 */
import { api } from '../api.js';
import { createAutosave } from '../autosave.svelte.js';
import { deletedToast, restoreGroup } from '../trash.js';
import { dismissToast, reloadCaseSoon, toast } from '../state.svelte.js';
import { dayOf, heldAt, isoOf, nameAt, readFacts, readKnown, STATES, today } from './day.js';
import { allSaved, isSaving } from './inTurn.js';
import { moveTo } from './peopleEdits.js';
import { seats } from './peopleStart.js';
import { familyShown, forcesShown } from './seeds.js';
import { emptySpec, followed, fullSpec, isBare, sceneAsk, VIEWS } from './spec.js';
import { carry, same } from './specMerge.js';
import { cutShort, sentence } from './words.js';

/**
 * What is read and never edited in place. Not a plain object, so Svelte hands it out as it is:
 * a scene of 3,000 entities behind a proxy each costs more to read than to draw.
 */
class Read {
  constructor(fields) { Object.assign(this, fields); }
}
const EMPTY = new Read({ entities: {}, links: [], statements: [], sources: {}, outside: {}, truncated: false });
/** A copy no later change reaches. */
const plain = (value) => structuredClone($state.snapshot(value));
/** How far Undo goes back. */
const KEPT = 100;
/** The most the case deletes in one go (`EntityDeleteIn`). */
const LOT = 200;
/** How often a save is joined with another's before saying it cannot. */
const JOINS = 4;
const HELD = 'The wall could not be saved, so it stays open.';
const PASSED = 'Another wall or another case was opened meanwhile.';
/** A step not begun because the wall is being left. */
class Parted extends Error {}
/** Asked again, the case would answer the same: not a server away or one that failed. */
const refusal = (error) => error.status >= 400 && error.status < 500;

export function createWall() {
  const wall = $state({
    caseId: null,
    /** The case's walls: `[{ name, title, view, cards, updated_at, thumb }]`. */
    list: [],
    listed: false,
    name: null,
    title: '',
    spec: emptySpec(),
    /** What the case holds for it (`POST /walls/scene`). */
    scene: EMPTY,
    /** 'idle' | 'opening' | 'ready' | 'gone', the last once it was deleted elsewhere. */
    status: 'idle',
    error: '',
    /** What is picked: `{ kind: 'entity' | 'link' | 'statement' | 'free' | 'line' | 'group', id }`. */
    sel: null,
    /** How many times a program had most of the wall laid out again: the eye goes back to the whole of it. */
    laid: 0,
    /** Several cards picked at once, by id. */
    many: [],
    /** The day being looked at while the time bar moves; null is the wall's own. */
    peek: null,
    undos: [],
    redos: [],
  });

  const facts = $derived(readFacts(wall.scene));
  const known = $derived(readKnown(facts));
  const day = $derived(wall.peek ?? dayOf(wall.spec.day) ?? today());

  let revision = null;
  /** The layout as the case last kept it, to tell what was changed here from what was elsewhere. */
  let kept = null;
  /** The walls made here since the page was loaded, which nobody else has seen. */
  const made = new Set();
  let asked = 0;
  /** Where a write goes, held from its first word to its last: the case may change under it. */
  const here = () => ({
    turn: asked, name: wall.name, id: wall.caseId,
    case: `/api/cases/${encodeURIComponent(wall.caseId)}`, walls: `/api/cases/${encodeURIComponent(wall.caseId)}/walls`,
  });
  const still = (at) => at.turn === asked && at.id === wall.caseId;

  // -- the case's walls ---------------------------------------------------------------

  async function refresh(caseId = wall.caseId) {
    wall.caseId = caseId;
    if (!caseId) {
      wall.list = [];
      wall.listed = true;
      return;
    }
    const list = await api.get(`/api/cases/${encodeURIComponent(caseId)}/walls`);
    if (wall.caseId !== caseId) return;
    wall.list = list;
    wall.listed = true;
  }

  /** The case being gone to while the open wall is put away: `{ id, done }`. */
  let bound = null;
  /**
   * Go to a case's walls, what was open elsewhere put away there first. The last case asked for is
   * the one gone to: back to the first before its wall was left, and that wall stays open.
   */
  function enter(caseId) {
    if (bound?.id === caseId) return bound.done;
    bound = null;
    if (wall.caseId === null || wall.caseId === caseId) return refresh(caseId);
    const trip = { id: caseId, done: null };
    bound = trip;
    const going = () => bound === trip;
    trip.done = (async () => {
      // the case is already another one: a wall that cannot be saved cannot be stayed on
      if (await ready(going, true)) await clear();
      if (!going()) return;
      bound = null;
      Object.assign(wall, { list: [], listed: false });
      made.clear();
      await refresh(caseId);
    })();
    return trip.done;
  }

  // -- saving -------------------------------------------------------------------------

  /** A new name on its way to the case: what is saved after it goes to that one. */
  let renaming = Promise.resolve();
  const autosave = createAutosave({ write: async () => { await renaming; await write(here()); } });

  /**
   * The reading a wall is kept and opened in: the one on screen, or, while that one has nothing,
   * one that has cards. `there` counts only what the case still holds.
   */
  function shownIn(there = () => true) {
    const { spec } = wall;
    const has = {
      people: () => spec.people.free.length > 0 || Object.keys(spec.people.cards).some(there),
      orbat: () => { const { roots, loose } = forcesShown(facts, spec); return [...roots, ...loose].some(there); },
      family: () => familyShown(facts, spec).roots.some(there),
    };
    return has[spec.view]?.() ? spec.view : VIEWS.find(({ id }) => has[id]())?.id ?? spec.view;
  }
  /** The layout as it is sent to be kept. */
  const toKeep = () => ({ ...plain(wall.spec), view: shownIn() });

  async function write(at, joined = 0) {
    if (!at.name || wall.status === 'gone') return;
    const spec = toKeep();
    try {
      const saved = await api.post(at.walls, { title: wall.title, name: at.name, revision, spec });
      if (!still(at)) return;
      revision = saved.revision;
      kept = spec;
    } catch (e) {
      if (!still(at)) return;
      if (e.status === 404) return void (wall.status = 'gone');
      if (e.status !== 409 || joined >= JOINS) throw e;
      await join(at);
      await write(at, joined + 1);
    }
  }

  /** Somebody else saved it: read it again, and do here again what was done since it was read. */
  async function join(at) {
    let theirs;
    try {
      theirs = await api.get(`${at.walls}/${encodeURIComponent(at.name)}`);
    } catch (e) {
      if (e.status === 404 && still(at)) wall.status = 'gone';
      throw e;
    }
    if (!still(at)) return;
    if (theirs.revision === revision) throw new Error('This wall could not be saved here.');
    const base = kept ?? theirs.spec;
    const both = !same(base, plain(wall.spec));
    kept = fullSpec(theirs.spec);
    revision = theirs.revision;
    wall.title = theirs.title;
    const asks = scope(wall.spec);
    wall.spec = carry(fullSpec(plain(kept)), base, plain(wall.spec));
    toast(both ? 'This wall was also changed elsewhere. It now holds both.' : 'This wall was changed elsewhere, and is shown as it is now.');
    if (scope(wall.spec) !== asks) await read().catch(() => {});
  }

  /**
   * The picture its card in the list shows, drawn by the canvas once the wall has been quiet. A
   * drawing takes a while: which wall it is of is said by who drew it, not read again here.
   */
  async function keepThumb({ caseId, name }, blob) {
    if (!blob || !caseId || !name) return;
    const form = new FormData();
    form.append('file', blob, 'wall.png');
    await api.put(`/api/cases/${encodeURIComponent(caseId)}/walls/${encodeURIComponent(name)}/thumb`, form);
  }

  // -- opening ------------------------------------------------------------------------

  function letGo() {
    asked += 1;
    Object.assign(wall, { name: null, title: '', spec: emptySpec(), scene: EMPTY, status: 'idle', error: '', sel: null, many: [], peek: null, undos: [], redos: [] });
    revision = null;
    kept = null;
    sceneText = '';
    renamed.clear();
    looked.clear();
  }

  /** The readings already looked at since the wall was opened: the first look chooses where to stand. */
  const looked = new Set();
  const firstLook = (view) => !looked.has(view) && Boolean(looked.add(view));

  let trips = 0;
  /** Go somewhere: answers whether that is still where the analyst is going. What was asked last is. */
  function setOut() {
    const trip = ++trips;
    const { caseId } = wall;
    return () => trip === trips && caseId === wall.caseId && !bound;
  }
  /** Whether the wall open now is still the one open, for what waits on something else and then writes. */
  function mark() {
    const at = here();
    return () => still(at);
  }

  /**
   * Let the open wall come to rest: an act of several steps stops at its next one, an undo ends,
   * what was changed is saved, and what was changed meanwhile.
   */
  async function finish() {
    let told = null;
    const late = setTimeout(() => { told = toast('Finishing what was being filed…', 'info', 0); }, 700);
    let last;
    try {
      do {
        // what was typed is saved to its end: only what goes on by itself is stopped
        await allSaved();
        const acts = gathered();
        for (const act of acts) act.cut = true;
        last = turning;
        await Promise.allSettled([...acts.map((act) => act.run), last]);
        await autosave.flush();
      } while (gathered().length || isSaving() || turning !== last || (autosave.pending && !autosave.unsaved));
    } finally {
      clearTimeout(late);
      if (told !== null) dismissToast(told);
    }
  }
  /**
   * Before a wall is left: false when somewhere else was asked for meanwhile. One that could not be
   * saved is not left, unless there is no staying (`anyway`).
   */
  async function ready(going, anyway = false) {
    await finish();
    if (!going()) return false;
    if (autosave.unsaved && !anyway) throw new Error(HELD);
    return true;
  }
  /** Leave it, with nothing waited for since `ready`. `next` is the wall opened in its place. */
  async function clear(next = null, then = 'idle') {
    const bare = wall.status === 'ready' && wall.name !== next && isBare(wall.spec)
      ? { at: here(), revision, title: wall.title, quiet: made.has(wall.name) && !wall.undos.length && !wall.redos.length } : null;
    if (autosave.unsaved) toast(`What was last changed on “${wall.title}” was not saved: ${autosave.state.error}`, 'danger');
    else closing(); // a change made since the last look at it goes on its own
    autosave.cancel();
    letGo();
    const at = here();
    // the list does not show it on its way out
    wall.status = bare ? 'opening' : then;
    if (bare) await dropBare(bare);
    if (still(at)) wall.status = then;
  }

  /**
   * A wall left with nothing on it is not kept. The case's copy is read first: what another tab
   * put on it stays. One that held something, or was here before, says so and can be brought back.
   */
  async function dropBare({ at, revision: seen, title, quiet }) {
    try {
      const now = await api.get(`${at.walls}/${encodeURIComponent(at.name)}`);
      if (now.revision !== seen || !isBare(fullSpec(now.spec))) return;
      const answer = await api.del(`${at.walls}/${encodeURIComponent(at.name)}`);
      made.delete(at.name);
      if (at.id === wall.caseId) wall.list = wall.list.filter((row) => row.name !== at.name);
      if (!quiet) deletedToast(at.id, answer, title);
    } catch {
      // it stays in the list, where it can be deleted by hand
    }
  }

  /** Open a wall of the case. Answers whether it is the one open: false when it could not be read, or another was asked for. */
  async function open(name) {
    const going = setOut();
    if (!(await ready(going))) return false;
    await clear(name, 'opening');
    if (!going()) return false;
    const at = here();
    try {
      const saved = await api.get(`${at.walls}/${encodeURIComponent(name)}`);
      if (!still(at)) return false;
      wall.name = saved.name;
      wall.title = saved.title;
      wall.spec = fullSpec(saved.spec);
      kept = plain(wall.spec);
      revision = saved.revision;
      await read();
      if (!still(at)) return false;
      const view = shownIn((id) => Boolean(wall.scene.entities[id]));
      if (view !== wall.spec.view) {
        wall.spec.view = view;
        await read();
      }
      if (!still(at)) return false;
      wall.status = 'ready';
      return true;
    } catch (e) {
      if (!still(at)) return false;
      letGo();
      wall.error = e.status === 404 ? 'This wall is no longer in the case.' : e.message;
      return false;
    }
  }

  let reading = 0;
  let sceneText = '';
  let holds = 0;
  let late = false;

  /** The facts again, after an act here or elsewhere. What is on screen stays until they come. */
  async function read() {
    const at = here();
    if (!at.id || !at.name) return;
    const turn = ++reading;
    const scene = await api.post(`${at.walls}/scene`, sceneAsk(wall.spec));
    if (turn !== reading || !still(at)) return;
    const text = JSON.stringify(scene);
    if (text !== sceneText) {
      sceneText = text;
      // two of its cards were made one since: the layout follows, and is saved with its next change
      if (Object.keys(scene.moved ?? {}).length) wall.spec = followed(plain(wall.spec), scene.moved);
      wall.scene = new Read({ ...EMPTY, ...scene });
    }
    seat();
  }
  /** Give a place to what was put on the wall with none, and leave the rest where it is. */
  function seat() {
    const spots = seats(wall.spec, wall.scene, day);
    if (!spots.size) return;
    moveTo(wall.spec, spots, { auto: true });
    if (spots.size * 2 > Object.keys(wall.spec.people.cards).length) wall.laid += 1;
    autosave.schedule();
  }
  /** `read`, waited with while something is held in hand. */
  async function reload() {
    if (holds) late = true;
    else await read();
  }
  /**
   * The case changed: the facts again, and the layout when a program or another tab saved it since.
   * What waits to be saved here meets theirs as it is saved (`join`).
   */
  async function catchUp() {
    const row = wall.list.find((one) => one.name === wall.name);
    if (row?.revision > revision && wall.status === 'ready' && !autosave.pending && !holds) await join(here());
    await reload();
  }
  /** Keep the facts as they are while a card is dragged; answers how to let go. */
  function hold() {
    holds += 1;
    let done = false;
    return () => {
      if (done) return;
      done = true;
      holds -= 1;
      if (holds || !late) return;
      late = false;
      read().catch((e) => toast(e.message, 'danger'));
    };
  }

  /**
   * A new wall, kept in the case at once and opened: `{ title, view }`, and `spec` to start from.
   * Refused when it is not the one open in the end, so that nothing goes on to fill another.
   */
  async function create({ title = 'Wall', view = 'people', spec = null } = {}) {
    const at = here();
    const going = setOut();
    if (!(await ready(going))) throw new Error(PASSED);
    // the name of one left with nothing on it is free again
    if (wall.status === 'ready' && isBare(wall.spec)) await clear(null, 'opening');
    let saved;
    try {
      saved = await api.post(at.walls, { title, spec: spec ?? emptySpec(view) });
    } catch (e) {
      if (going() && !wall.name) wall.status = 'idle';
      throw e;
    }
    if (!going()) {
      if (!spec) await api.del(`${at.walls}/${encodeURIComponent(saved.name)}`).catch(() => {});
      throw new Error(PASSED);
    }
    made.add(saved.name);
    await follow(saved.name);
    return saved.name;
  }
  /** Open the wall just made. */
  async function follow(name) {
    if (!(await open(name))) throw new Error(wall.error || PASSED);
    await refresh();
  }

  /** Name a wall: the open one, or another of the list. */
  async function rename(title, name = wall.name) {
    const wanted = title.trim();
    if (!name || !wanted) return;
    const at = here();
    if (name === wall.name) {
      if (wanted === wall.title) return;
      await autosave.flush();
      if (!still(at)) return;
      const spec = toKeep();
      const given = (async () => {
        const saved = await api.post(at.walls, { title: wanted, name, revision, spec });
        if (!still(at)) return;
        if (made.delete(name)) made.add(saved.name);
        Object.assign(wall, { name: saved.name, title: saved.title });
        revision = saved.revision;
        kept = spec;
      })();
      renaming = given.catch(() => {});
      await given;
    } else {
      const other = await api.get(`${at.walls}/${encodeURIComponent(name)}`);
      if (wanted === other.title) return;
      await api.post(at.walls, { title: wanted, name, revision: other.revision, spec: other.spec });
    }
    await refresh();
  }

  /** A copy to try a theory on, opened. */
  async function copy(name = wall.name) {
    const at = here();
    const going = setOut();
    if (!(await ready(going))) throw new Error(PASSED);
    const saved = await api.post(`${at.walls}/${encodeURIComponent(name)}/duplicate`);
    if (!going()) throw new Error(PASSED);
    await follow(saved.name);
  }

  /** A wall that was deleted elsewhere, kept as a new one with what is on screen. */
  async function rescue() {
    const { title } = wall;
    const spec = plain(wall.spec);
    autosave.cancel();
    return create({ title, spec });
  }

  async function remove(name = wall.name) {
    const at = here();
    const own = name === wall.name;
    if (own) await finish();
    const answer = await api.del(`${at.walls}/${encodeURIComponent(name)}`);
    if (own && still(at)) {
      autosave.cancel();
      letGo();
    }
    await refresh();
    return answer;
  }

  /** The page is closing: what is still unsaved goes with it, if the browser lets it. */
  function closing() {
    if (!autosave.pending || !wall.name || wall.status === 'gone') return;
    api.post(here().walls, { title: wall.title, name: wall.name, revision, spec: toKeep() }, { keepalive: true }).catch(() => {});
  }

  /** Back to the case's walls. One that cannot be saved stays open and says so, unless left `anyway`. */
  async function leave({ anyway = false } = {}) {
    if (await ready(setOut(), anyway)) await clear();
  }

  // -- undo ---------------------------------------------------------------------------

  /**
   * What is on its way to the case, in the order it was begun: `{ label, at, begun, run, over, entry }`,
   * `over` once the case holds it, `entry` the step of Undo it made. An act of several steps also has
   * `steps`, `cut` once its wall is being left, and `stopped` when a step was not begun for it.
   */
  let flying = $state.raw([]);
  let stamps = 0;
  function fly(act, go) {
    Object.assign(act, { at: here(), begun: (stamps += 1) });
    flying = [...flying, act];
    act.run = go();
    const landed = () => { flying = flying.filter((one) => one !== act); };
    act.run.then(landed, landed);
    return act.run;
  }
  const gathered = () => flying.filter((one) => one.steps);
  /** The last thing begun on this wall and still on its way. */
  const underWay = () => flying.findLast((one) => !one.over && still(one.at));

  /**
   * The act of several steps that asks for a step, while it asks. Several can be under way, and
   * the analyst goes on by hand meanwhile: a step is of the act whose wall (`inside`) it is asked
   * of, and asked of the wall itself it is one of its own.
   */
  let asking = null;
  const owner = () => (asking && !asking.over ? asking : null);
  function askedBy(act, go) {
    const was = asking;
    asking = act;
    try {
      return go();
    } finally {
      asking = was;
    }
  }
  /** `on`, the wall as whoever asks reads it (`knownWall`), as an act of several steps is given it. */
  function inside(act, on) {
    const names = Object.entries(Object.getOwnPropertyDescriptors(store)).filter(([, { value }]) => typeof value === 'function').map(([name]) => name);
    const its = Object.create(on, Object.fromEntries(names.map((name) => [name, { value: (...given) => askedBy(act, () => on[name].apply(its, given)) }])));
    return its;
  }

  /** Remember a step: as one of `act`'s, or as the wall's own, made by what `flew` when it took a while. */
  function did(entry, act, flew = null) {
    if (act && !act.over) return void act.steps.push(entry);
    const last = entry instanceof Read ? entry : new Read(entry);
    last.at = stamps += 1;
    if (flew) flew.entry = last;
    wall.undos = [...wall.undos.slice(1 - KEPT), last];
    // what was undone since this was begun can still be done again
    wall.redos = wall.redos.filter((one) => one.at > (flew?.begun ?? last.at));
  }
  /** The answer to a step asked by an act whose wall is being left, or null to go on. */
  function halted(act) {
    if (!act?.cut) return null;
    act.stopped = true;
    const answer = Promise.reject(new Parted('Not done: the wall was being left.'));
    answer.catch(() => {}); // a move nobody waits for
    return answer;
  }

  /** The steps of one act as one entry. A way that failed halfway is taken up where it stopped. */
  function asOne(label, steps, at) {
    let holding = steps.length;
    /** By step, the lot it was deleted in: `{ group, back }`, brought back whole by the first of them. */
    const lots = [];
    /**
     * The last steps still done that are one deletion: what they added, the ties that go with it,
     * and the cards, which are the wall's own. One by one, 190 names take half a minute.
     */
    function lotOf() {
      const ids = new Set();
      const ties = [];
      let from = holding;
      while (from && ids.size < LOT && (steps[from - 1].adds || steps[from - 1].ties || steps[from - 1].after)) {
        from -= 1;
        if (steps[from].adds) ids.add(steps[from].adds);
        if (steps[from].ties) ties.push(steps[from].ties);
      }
      return ids.size > 1 && ties.every((ends) => ends.some((id) => ids.has(id))) ? { from, ids: [...ids] } : null;
    }
    const walk = (go) => async () => {
      try {
        await go();
      } finally {
        if (still(at)) await settle();
        else reloadCaseSoon();
      }
    };
    return new Read({
      label,
      /** Whether a part of it is still done. */
      partly: () => holding > 0,
      undo: walk(async () => {
        let refused = null;
        let apart = false;
        while (holding) {
          const lot = apart ? null : lotOf();
          if (lot) {
            let group;
            try {
              group = (await api.post(`${at.case}/entities/delete`, { ids: lot.ids }))?.trash;
            } catch (e) {
              if (!refusal(e)) throw e;
              // one of them is gone already: the rest goes one by one
              apart = true;
              continue;
            }
            const shared = { group, back: false };
            while (holding > lot.from) {
              const step = steps[holding - 1];
              if (step.after) await step.undo();
              else lots[holding - 1] = shared;
              holding -= 1;
            }
            continue;
          }
          // what the case will not take back holds up nothing of the rest
          await steps[holding - 1].undo().catch((e) => { if (!refusal(e)) throw e; refused ??= e; });
          holding -= 1;
        }
        if (refused) throw steps.length > 1 ? Object.assign(new Error(`${refused.message} The rest of “${label}” was undone.`), { status: refused.status, said: true }) : refused;
      }),
      redo: walk(async () => {
        while (holding < steps.length) {
          const lot = lots[holding];
          if (!lot) await steps[holding].redo();
          else if (!lot.back) {
            await restoreGroup(at.id, lot.group);
            lot.back = true;
          }
          lots[holding] = null;
          holding += 1;
        }
      }),
    });
  }

  /**
   * Several changes as one: `together('Added Ilse Corin', async (wall) => { … })`. The steps of it
   * are those asked of the wall it is given: what is done by hand meanwhile is not taken back with
   * it. What was done before a step failed stays done, and is taken back as one. So it is when the
   * wall is left halfway: the next step is not begun, and what was filed is said, with its Undo.
   */
  async function together(label, go) {
    const outer = owner();
    if (outer) return halted(outer) ?? askedBy(null, () => go(this));
    const at = here();
    const own = { label, steps: [], over: false, cut: false, stopped: false };
    return fly(own, async () => {
      let value;
      let failed = null;
      try {
        value = await go(inside(own, this));
      } catch (e) {
        failed = e;
      }
      own.over = true;
      const { steps } = own;
      const entry = steps.length ? asOne(label, steps, at) : null;
      if (entry && still(at)) {
        did(entry, null, own);
        await settle();
      }
      if (own.stopped) {
        const filed = steps.filter((one) => !one.after).map((one) => one.label);
        const said = cutShort(label, filed);
        // whoever waited for it says the same words: they are shown once, with the way back
        if (filed.length) toast(said, 'warn', 12000, { label: 'Undo', onClick: undoOf(entry, at) });
        throw new Parted(said);
      }
      if (failed) throw failed;
      return value;
    });
  }

  /** The last thing done, or undone, unless something else was begun since that is still on its way. */
  function latest(list) {
    const act = underWay();
    const entry = list.at(-1);
    return !act || entry?.at > act.begun ? entry : null;
  }
  /** What Undo or Redo takes: that, or else what is on its way, once it is done. */
  async function due(list) {
    const act = underWay();
    const entry = latest(wall[list]);
    if (entry || !act) return entry;
    await Promise.allSettled([act.run]);
    return list === 'undos' ? act.entry : wall.redos.at(-1);
  }
  let turning = Promise.resolve();
  function step(from, to, way, which = null) {
    turning = turning.then(async () => {
      const entry = which ?? await due(from);
      const at = here();
      const place = wall[from].indexOf(entry);
      if (place < 0) return;
      wall[from] = wall[from].filter((one) => one !== entry);
      try {
        await entry[way]();
        entry.undone = way === 'undo';
        entry.at = stamps += 1;
        if (still(at)) wall[to] = [...wall[to], entry];
      } catch (e) {
        if (!refusal(e)) {
          // the server was away: the step waits where it was for another try
          if (still(at)) wall[from] = [...wall[from].slice(0, place), entry, ...wall[from].slice(place)];
          toast(e.message, 'danger');
          return;
        }
        // refused each time, it would bar the steps before it
        if (way === 'redo' && still(at) && entry.partly?.()) wall.undos = [...wall.undos, entry];
        toast(e.said ? e.message : `${e.message} “${entry.label}” can no longer be ${way === 'undo' ? 'undone' : 'done again'}.`, 'danger');
      }
    });
    return turning;
  }
  const undo = () => step('undos', 'redos', 'undo');
  const redo = () => step('redos', 'undos', 'redo');

  /**
   * Undo for a message that stays a while: it takes back that very step, whatever was done, opened
   * or left since. The facts of a wall that was left are still taken back, in the case they are in.
   */
  function undoOf(entry, at = here()) {
    return () => {
      if (entry?.undone) return undefined;
      if (entry && !still(at) && !entry.after) {
        entry.undone = true;
        turning = turning.then(() => entry.undo()).catch((e) => toast(e.message, 'danger'));
        return turning;
      }
      if (entry && still(at) && wall.undos.at(-1) === entry) return step('undos', 'redos', 'undo', entry);
      return void toast(still(at) ? 'Something else was done since. Undo in the bar goes back one step at a time.' : 'That wall is no longer open.');
    };
  }
  /** `undoOf` the act just done, by its label. */
  const undoLast = (label) => undoOf(wall.undos.findLast((one) => one.label === label));

  // -- the layout ---------------------------------------------------------------------

  /** The scene is asked again only when the cards, the forces or the family changed. */
  const scope = (spec) => JSON.stringify(sceneAsk(spec));

  async function moveSpec(change) {
    const before = scope(wall.spec);
    change();
    autosave.schedule();
    if (scope(wall.spec) === before) return;
    try {
      await read();
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  /**
   * Change the layout: `edit('Moved a card', (spec) => { … })`. The edits of one gesture given
   * the same `gather` are one step of Undo. Answers once the scene covers what the edit added.
   */
  function edit(label, change, { gather = null } = {}) {
    const own = owner();
    // left once the case holds all of it, an act still puts it on the wall: that waits for nothing
    if (own?.stopped) return halted(own);
    const at = here();
    const before = plain(wall.spec);
    const after = structuredClone(before);
    change(after);
    if (same(before, after)) return Promise.resolve();
    const last = wall.undos.at(-1);
    if (gather && last?.gather === gather && !own) {
      // this change and no other: a day turned between the two is not of the gesture
      last.after = carry(last.after, before, after);
      last.at = stamps += 1;
    } else {
      const entry = { label, gather, before, after };
      did(Object.assign(entry, {
        async undo() { if (still(at)) await moveSpec(() => carry(wall.spec, this.after, this.before)); },
        async redo() { if (still(at)) await moveSpec(() => carry(wall.spec, this.before, this.after)); },
      }), own);
    }
    return moveSpec(() => carry(wall.spec, before, after));
  }

  /** What is looked at rather than arranged (the camera, the reading, what is shown): saved, not undone. */
  function look(change) {
    void moveSpec(() => change(wall.spec));
  }

  // -- the case -----------------------------------------------------------------------

  /**
   * Run one act on the case, read the scene again, and remember how to take it back. `go`
   * answers `{ value, undo, redo }`, the value alone when the case held all of it already; `adds`
   * is the entity it filed, `ties` the two ends of the tie it filed, for `asOne` to delete many in
   * one go. Several acts made one go through `together`.
   */
  function act(label, go) {
    const own = owner();
    const stopped = halted(own);
    if (stopped) return stopped;
    const at = here();
    const flight = { label, over: false };
    const run = async () => {
      const done = await go(at);
      flight.over = true;
      const turned = (way) => async () => {
        await done[way]();
        if (still(at)) await settle();
        else reloadCaseSoon();
      };
      if (still(at)) {
        // the act it is a step of reads the scene once, when it ends
        const part = own && !own.over;
        if (done.undo) did(part ? { label, undo: done.undo, redo: done.redo, adds: done.adds, ties: done.ties } : { label, undo: turned('undo'), redo: turned('redo') }, own, own ? null : flight);
        if (!part) await settle();
      } else reloadCaseSoon();
      return done.value;
    };
    return own ? run() : fly(flight, run);
  }
  /** The act is done whatever this answers: a scene that could not be read says so by itself. */
  async function settle() {
    reloadCaseSoon();
    try {
      await reload();
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  /** A tie filed again after an Undo has another id: older steps still name the first. */
  const renamed = new Map();
  const nowId = (id) => { let held = id; while (renamed.has(held)) held = renamed.get(held); return held; };

  /** Delete an entity of the case, or several in one go, and how to bring those very ones back. */
  function gone(at, id) {
    const ids = [id].flat();
    let groups = [];
    const back = async () => { for (const group of groups) if (group) await restoreGroup(at.id, group); };
    return {
      back,
      go: async () => {
        groups = [];
        if (ids.length === 1) return void groups.push((await api.del(`${at.case}/entities/${ids[0]}`))?.trash);
        await orNothing(async () => {
          for (let i = 0; i < ids.length; i += LOT) groups.push((await api.post(`${at.case}/entities/delete`, { ids: ids.slice(i, i + LOT) }))?.trash);
        }, back);
      },
    };
  }

  /** File a new person, unit, account, place…: `{ type, label, attrs }`. Answers the entity. */
  function addEntity({ type, label, attrs = {} }) {
    return act(`Added ${label}`, async (at) => {
      const entity = await api.post(`${at.case}/entities`, { type, label, attrs });
      const trip = gone(at, entity.id);
      return { value: entity, undo: trip.go, redo: trip.back, adds: entity.id };
    });
  }

  /**
   * Change an entity's name, fields or kind: `patchEntity(id, { label?, attrs?, type? })`, an attr
   * null to clear it. A kind its ties or its photos do not fit is refused with why.
   */
  function patchEntity(id, patch) {
    const now = wall.scene.entities[id];
    const before = {};
    if ('label' in patch) before.label = now?.label;
    if ('type' in patch) before.type = now?.type;
    if (patch.attrs) before.attrs = Object.fromEntries(Object.keys(patch.attrs).map((key) => [key, now?.attrs?.[key] ?? null]));
    return act(`Edited ${now?.label ?? 'a card'}`, async (at) => {
      const put = (body) => api.patch(`${at.case}/entities/${id}`, body);
      return { value: await put(patch), undo: () => put(before), redo: () => put(patch) };
    });
  }

  /** `held` are the ties the case had: it holds one undated tie of a kind for a pair, and answers that one. */
  async function fileLink(at, { type, from, to, nature = null, confidence = null, status = null }, held = []) {
    // a proposal filed again is still one
    const link = await api.post(`${at.case}/links`, { from_id: from, to_id: to, type, ...(nature ? { nature } : {}), ...(status === 'suggested' ? { status } : {}) });
    if (confidence === null || held.some((one) => one.id === link.id)) return link;
    return orNothing(() => api.patch(`${at.case}/links/${link.id}`, { confidence }), () => api.del(`${at.case}/links/${link.id}`));
  }
  /** The rest of an act of several writes: refused, what it had filed is taken back. */
  async function orNothing(go, back) {
    try {
      return await go();
    } catch (e) {
      await back().catch(() => {});
      throw e;
    }
  }

  /**
   * Tie two entities with no date: `{ type, from, to, nature?, confidence? }`. Answers the link. One
   * the case held already keeps its rating, and Undo gives it back as it was: there is no step of
   * Undo when nothing of it changed.
   */
  function tie(link) {
    const held = known.scene.links;
    return act('Tied two cards', async (at) => {
      const filed = await fileLink(at, link, held);
      const was = held.find((one) => one.id === filed.id);
      if (!was) return {
        value: filed,
        ties: [link.from, link.to],
        undo: () => api.del(`${at.case}/links/${nowId(filed.id)}`),
        redo: async () => { const last = nowId(filed.id); renamed.set(last, (await fileLink(at, link)).id); },
      };
      const put = (body) => api.patch(`${at.case}/links/${nowId(was.id)}`, body);
      const worded = (was.nature ?? null) !== (filed.nature ?? null);
      const proposed = was.status === 'suggested';
      if (!worded && !proposed) return { value: filed };
      return {
        value: filed,
        undo: async () => {
          if (worded) await put({ nature: was.nature ?? null });
          // on its own: what is confirmed is not reworded by a proposal
          if (proposed) await put({ status: 'suggested' });
        },
        redo: () => fileLink(at, link, held),
      };
    });
  }

  /** Change an undated tie: `{ type?, nature?, confidence?, status? }`. */
  function patchTie(id, patch) {
    const now = known.scene.links.find((link) => link.id === id) ?? {};
    const before = Object.fromEntries(Object.keys(patch).map((key) => [key, now[key] ?? null]));
    return act('Edited a tie', async (at) => {
      const put = (body) => api.patch(`${at.case}/links/${nowId(id)}`, body);
      return { value: await put(patch), undo: () => put(before), redo: () => put(patch) };
    });
  }

  function untie(id) {
    const now = { ...known.scene.links.find((link) => link.id === id) };
    return act('Removed a tie', async (at) => {
      const drop = () => api.del(`${at.case}/links/${nowId(id)}`);
      await drop();
      return { undo: async () => { const last = nowId(id); renamed.set(last, (await fileLink(at, now)).id); }, redo: drop };
    });
  }

  /**
   * Turn an undated tie round: `link`, `{ type, from, to, nature?, confidence? }`, takes the place of
   * the one called `id`. The case holds one of a kind between two and no loop of command or descent,
   * so the first goes before the second is filed, and is filed again when that one is refused. One
   * step, which leaving the wall cannot stop between the two. Answers the link.
   */
  function turnTie(id, link) {
    const first = { ...known.scene.links.find((one) => one.id === id) };
    const own = owner();
    return act('Turned a tie round', async (at) => {
      const file = async (called, one) => { const last = nowId(called); renamed.set(last, (await fileLink(at, one)).id); };
      const drop = (called) => api.del(`${at.case}/links/${nowId(called)}`);
      await drop(id);
      let filed;
      try {
        filed = await fileLink(at, link);
      } catch (e) {
        await file(id, first);
        if (still(at)) {
          if (!own) await settle();
          if (wall.sel?.kind === 'link' && wall.sel.id === id) wall.sel = { kind: 'link', id: nowId(id) };
        }
        throw e;
      }
      const swap = (gone, back, one, other) => async () => {
        await drop(gone);
        try {
          await file(back, one);
        } catch (e) {
          await file(gone, other);
          throw e;
        }
      };
      return { value: filed, undo: swap(filed.id, id, first, link), redo: swap(id, filed.id, link, first) };
    });
  }

  /**
   * The body a statement is filed with, and what it says in words. No sentence is sent unless one
   * was written: the case makes it of the fields, and keeps it so when a name is corrected.
   */
  function claimBody({ states, about, joins = null, at = null, value = null, label = null, cites = [], ...rest }) {
    const target = STATES[states].target === 'value' ? value : joins ?? at;
    const who = nameAt(known, about, day) || rest.aboutLabel || '';
    const what = STATES[states].target === 'value' ? value : known.scene.entities[target]?.label ?? rest.targetLabel ?? '';
    const { targetLabel: _target, aboutLabel: _about, ...fields } = rest;
    const body = {
      ...(label ? { statement: label.slice(0, 300) } : {}),
      states,
      about: [about],
      joins: joins ? [joins] : [],
      at: at ? [at] : [],
      cites,
      ...(value === null ? {} : { value }),
      ...Object.fromEntries(Object.entries(fields).filter(([, given]) => given !== null && given !== undefined)),
    };
    return { body, words: label ?? sentence(states, who, what, { ...rest, value }) };
  }

  /**
   * State a dated or a sourced fact: `{ states, about, joins | at | value, when, count, condition,
   * confidence, cites, method, verbatim, contradicts }`. No other end says there is none from
   * that day. `when` is one day (from then on) or `A/B` (between the two). Answers the claim.
   * `aboutLabel` and `targetLabel` name an end the scene does not hold yet.
   */
  function say(statement) {
    const { contradicts = [], ...said } = statement;
    const { body, words } = claimBody(said);
    return act(words, async (at) => {
      const { entity } = await api.post(`${at.case}/timeline/claims`, body);
      const trip = gone(at, entity.id);
      await orNothing(async () => {
        for (const id of contradicts) await fileLink(at, { type: 'contradicts', from: entity.id, to: id });
      }, trip.go);
      return { value: entity, undo: trip.go, redo: trip.back, adds: entity.id };
    });
  }

  /** Change a statement: any of `say`'s fields, by the names the route takes. */
  function patchClaim(id, patch) {
    const now = known.scene.statements.find((claim) => claim.id === id) ?? {};
    const was = {
      statement: now.label, when: now.when?.raw ?? null, when_zone: now.when_zone ?? null, value: now.value ?? null, count: now.count ?? null, condition: now.condition ?? null,
      ends: Boolean(now.when && now.when.start === null), confidence: now.confidence ?? null, method: now.method ?? null, verbatim: now.verbatim ?? null, status: now.status ?? 'confirmed',
      states: now.states, about: now.about ? [now.about] : [], joins: now.joins ? [now.joins] : [], at: now.at ? [now.at] : [], cites: [...(now.cites ?? [])],
    };
    // a day written again is not on the clock of the hour it was: the two go back together
    const keys = [...Object.keys(patch), ...('when' in patch ? ['when_zone'] : [])];
    const before = Object.fromEntries(keys.map((key) => [key, was[key] ?? null]));
    return act('Edited a statement', async (at) => {
      const put = (body) => api.patch(`${at.case}/timeline/claims/${id}`, body);
      return { value: await put(patch), undo: () => put(before), redo: () => put(patch) };
    });
  }

  /**
   * Two cards were made one (`MergeSubjects`, whose answer this takes): read them so, and
   * remember how to part them again.
   */
  async function joined({ merge, survivor, other, label = 'Made two cards one' }) {
    const at = here();
    const before = plain(wall.spec);
    // the layout as the case will have it followed, in every reading: what is taken back is that
    const after = followed(before, { [other]: survivor });
    let id = merge;
    await act(label, async () => ({
      undo: async () => {
        await api.post(`${at.case}/merges/${encodeURIComponent(id)}/undo`);
        if (!still(at)) return;
        carry(wall.spec, after, before);
        autosave.schedule();
      },
      redo: async () => { id = (await api.post(`${at.case}/entities/${encodeURIComponent(survivor)}/merge`, { other })).merge; },
    }));
  }

  /** Delete an entity or a statement from the case, to its Trash; `id` may be several, gone in one go. */
  function drop(id, label = 'Deleted') {
    return act(label, async (at) => {
      const trip = gone(at, id);
      await trip.go();
      return { undo: trip.back, redo: trip.go };
    });
  }

  // -- picking ------------------------------------------------------------------------

  function pick(kind, id) {
    wall.sel = kind && id ? { kind, id } : null;
    if (wall.sel) wall.many = [];
  }

  const store = {
    get state() { return wall; },
    /** `readFacts` of the scene: what `lib/wall/day.js` answers from, and what is drawn. */
    get facts() { return facts; },
    /** The same with what the case says of things that are not on the wall, by name (`readKnown`): for the card and the gaps. */
    get known() { return known; },
    /** The day the wall is read at, as a number. */
    get day() { return day; },
    get saving() { return autosave.state; },
    /** Whether the last save failed: leaving now would lose what it held. */
    get unsaved() { return autosave.unsaved; },
    get canUndo() { return wall.undos.length > 0 || Boolean(underWay()); },
    get canRedo() { return wall.redos.length > 0; },
    /** What Undo and Redo would take, in words. */
    get undoLabel() { return (latest(wall.undos) ?? underWay())?.label ?? ''; },
    get redoLabel() { return wall.redos.at(-1)?.label ?? ''; },
    entity: (id) => wall.scene.entities[id] ?? null,
    /** A tie of which a thing has one, that day (`heldAt`). */
    held: (states, id) => heldAt(facts, states, id, day),
    nameOf: (id) => nameAt(facts, id, day),
    /** Read the wall at a day (a number), or at today with null. */
    setDay(value) {
      wall.peek = null;
      look((spec) => { spec.day = value === null ? null : isoOf(value); });
    },
    /** Show a day while the bar moves, without keeping it; null puts the wall's own back. */
    peekDay(value) { wall.peek = value; },
    /** True the first time a reading is looked at since the wall was opened. */
    firstLook,
    enter, refresh, open, create, rename, copy, rescue, remove, leave, finish, closing, reload, catchUp, hold, mark, keepThumb,
    retrySave: () => autosave.flush(),
    edit, look, undo, redo, undoLast, act, together,
    addEntity, patchEntity, tie, patchTie, turnTie, untie, say, patchClaim, drop, joined,
    pick,
    pickMany(ids) { wall.sel = null; wall.many = [...ids]; },
  };
  return store;
}
