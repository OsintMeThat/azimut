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
 * together. A wall deleted meanwhile is `gone`: what it held stays on screen, to be kept as a
 * new one or let go.
 *
 * A wall opens on something: never kept in a reading that has nothing while another has cards
 * (`shownIn`), and one left with nothing on it at all goes (`dropBare`).
 */
import { api } from '../api.js';
import { createAutosave } from '../autosave.svelte.js';
import { deletedToast, restoreGroup } from '../trash.js';
import { reloadCaseSoon, toast } from '../state.svelte.js';
import { dayOf, heldAt, isoOf, nameAt, readFacts, readKnown, STATES, today } from './day.js';
import { familyShown, forcesShown } from './seeds.js';
import { emptySpec, followed, fullSpec, isBare, sceneAsk, VIEWS } from './spec.js';
import { carry, same } from './specMerge.js';
import { sentence } from './words.js';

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
/** How often a save is joined with another's before saying it cannot. */
const JOINS = 4;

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

  /** Go to a case's walls, what was open elsewhere saved there first. */
  async function enter(caseId) {
    if (wall.caseId !== null && wall.caseId !== caseId) {
      await leave();
      Object.assign(wall, { list: [], listed: false });
    }
    await refresh(caseId);
  }

  // -- saving -------------------------------------------------------------------------

  const autosave = createAutosave({ write: () => write(here()) });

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
    kept = fullSpec(theirs.spec);
    revision = theirs.revision;
    wall.title = theirs.title;
    const asks = scope(wall.spec);
    wall.spec = carry(fullSpec(plain(kept)), base, plain(wall.spec));
    toast('This wall was also changed elsewhere. It now holds both.');
    if (scope(wall.spec) !== asks) await read().catch(() => {});
  }

  /** The picture its card in the list shows, drawn by the canvas once the wall has been quiet. */
  async function keepThumb(name, blob) {
    if (!blob || !wall.caseId) return;
    const caseId = wall.caseId;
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

  /**
   * A wall left with nothing on it is not kept. The case's copy is read first: what another tab
   * put on it stays. One that held something, or was here before, says so and can be brought back.
   */
  async function dropBare() {
    if (wall.status !== 'ready' || !isBare(wall.spec)) return;
    const { name, title } = wall;
    const at = here();
    const quiet = made.has(name) && !wall.undos.length && !wall.redos.length;
    try {
      const now = await api.get(`${at.walls}/${encodeURIComponent(name)}`);
      if (!still(at) || now.revision !== revision || !isBare(fullSpec(now.spec))) return;
      autosave.cancel();
      const answer = await api.del(`${at.walls}/${encodeURIComponent(name)}`);
      made.delete(name);
      if (at.id === wall.caseId) wall.list = wall.list.filter((row) => row.name !== name);
      if (!quiet) deletedToast(at.id, answer, title);
    } catch {
      // it stays in the list, where it can be deleted by hand
    }
  }

  async function open(name) {
    await autosave.flush();
    if (name !== wall.name) await dropBare();
    letGo();
    const at = here();
    wall.status = 'opening';
    try {
      const saved = await api.get(`${at.walls}/${encodeURIComponent(name)}`);
      if (!still(at)) return;
      wall.name = saved.name;
      wall.title = saved.title;
      wall.spec = fullSpec(saved.spec);
      kept = plain(wall.spec);
      revision = saved.revision;
      await read();
      if (!still(at)) return;
      const view = shownIn((id) => Boolean(wall.scene.entities[id]));
      if (view !== wall.spec.view) {
        wall.spec.view = view;
        await read();
      }
      if (still(at)) wall.status = 'ready';
    } catch (e) {
      if (!still(at)) return;
      letGo();
      wall.error = e.status === 404 ? 'This wall is no longer in the case.' : e.message;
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
    if (text === sceneText) return;
    sceneText = text;
    // two of its cards were made one since: the layout follows, and is saved with its next change
    if (Object.keys(scene.moved ?? {}).length) wall.spec = followed(plain(wall.spec), scene.moved);
    wall.scene = new Read({ ...EMPTY, ...scene });
  }
  /** `read`, waited with while something is held in hand. */
  async function reload() {
    if (holds) late = true;
    else await read();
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

  /** A new wall, kept in the case at once: `{ title, view }`, and `spec` to start from. */
  async function create({ title = 'Wall', view = 'people', spec = null } = {}) {
    await autosave.flush();
    await dropBare();
    const saved = await api.post(here().walls, { title, spec: spec ?? emptySpec(view) });
    made.add(saved.name);
    await open(saved.name);
    await refresh();
    return saved.name;
  }

  /** Name a wall: the open one, or another of the list. */
  async function rename(title, name = wall.name) {
    const wanted = title.trim();
    if (!name || !wanted) return;
    const at = here();
    if (name === wall.name) {
      if (wanted === wall.title) return;
      await autosave.flush();
      const spec = toKeep();
      const saved = await api.post(at.walls, { title: wanted, name, revision, spec });
      if (!still(at)) return;
      if (made.delete(name)) made.add(saved.name);
      Object.assign(wall, { name: saved.name, title: saved.title });
      revision = saved.revision;
      kept = spec;
    } else {
      const other = await api.get(`${at.walls}/${encodeURIComponent(name)}`);
      if (wanted === other.title) return;
      await api.post(at.walls, { title: wanted, name, revision: other.revision, spec: other.spec });
    }
    await refresh();
  }

  /** A copy to try a theory on, opened. */
  async function copy(name = wall.name) {
    await autosave.flush();
    const saved = await api.post(`${here().walls}/${encodeURIComponent(name)}/duplicate`);
    await open(saved.name);
    await refresh();
  }

  /** A wall that was deleted elsewhere, kept as a new one with what is on screen. */
  async function rescue() {
    const { title } = wall;
    const spec = plain(wall.spec);
    autosave.cancel();
    return create({ title, spec });
  }

  async function remove(name = wall.name) {
    if (name === wall.name) autosave.cancel();
    const answer = await api.del(`${here().walls}/${encodeURIComponent(name)}`);
    if (name === wall.name) letGo();
    await refresh();
    return answer;
  }

  /** The page is closing: what is still unsaved goes with it, if the browser lets it. */
  function closing() {
    if (!autosave.pending || !wall.name || wall.status === 'gone') return;
    api.post(here().walls, { title: wall.title, name: wall.name, revision, spec: toKeep() }, { keepalive: true }).catch(() => {});
  }

  async function leave() {
    if (wall.status !== 'gone') await autosave.flush();
    await dropBare();
    autosave.cancel();
    letGo();
  }

  // -- undo ---------------------------------------------------------------------------

  /** What an act of several steps has done so far, one step of Undo in the end. */
  let gathering = null;
  function did(entry) {
    if (gathering) return void gathering.push(entry);
    wall.undos = [...wall.undos.slice(1 - KEPT), new Read(entry)];
    wall.redos = [];
  }

  /**
   * Several changes as one: `together('Added Ilse Corin', async () => { … })`. What was done
   * before a step failed stays done, and is taken back as one.
   */
  async function together(label, go) {
    if (gathering) return go();
    const at = here();
    const steps = [];
    gathering = steps;
    const run = fly((async () => {
      try {
        return await go();
      } finally {
        gathering = null;
        if (steps.length && still(at)) {
          const turned = (way, list) => async () => {
            try {
              for (const step of list()) await step[way]();
            } finally {
              if (still(at)) await settle();
            }
          };
          did({ label, undo: turned('undo', () => [...steps].reverse()), redo: turned('redo', () => steps) });
          await settle();
        }
      }
    })());
    return run;
  }

  /** The writes on their way: Undo waits for them, or it would take back the step before. */
  const flying = new Set();
  function fly(promise) {
    flying.add(promise);
    const landed = () => flying.delete(promise);
    promise.then(landed, landed);
    return promise;
  }

  let turning = Promise.resolve();
  function step(from, to, way) {
    turning = turning.then(async () => {
      await Promise.allSettled([...flying]);
      const entry = wall[from].at(-1);
      if (!entry) return;
      const at = here();
      wall[from] = wall[from].slice(0, -1);
      try {
        await entry[way]();
        if (still(at)) wall[to] = [...wall[to], entry];
      } catch (e) {
        toast(e.message, 'danger');
      }
    });
    return turning;
  }
  const undo = () => step('undos', 'redos', 'undo');
  const redo = () => step('redos', 'undos', 'redo');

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
    const before = plain(wall.spec);
    const after = structuredClone(before);
    change(after);
    if (same(before, after)) return Promise.resolve();
    const last = wall.undos.at(-1);
    if (gather && last?.gather === gather && !gathering) {
      last.after = after;
    } else {
      const entry = { label, gather, before, after };
      did(Object.assign(entry, {
        undo() { return moveSpec(() => carry(wall.spec, this.after, this.before)); },
        redo() { return moveSpec(() => carry(wall.spec, this.before, this.after)); },
      }));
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
   * answers `{ value, undo, redo }`; several acts made one go through `together`.
   */
  function act(label, go) {
    const at = here();
    return fly((async () => {
      const done = await go(at);
      const turned = (way) => async () => { await done[way](); if (still(at) && !gathering) await settle(); };
      if (still(at)) {
        did(gathering ? { label, undo: done.undo, redo: done.redo } : { label, undo: turned('undo'), redo: turned('redo') });
        if (!gathering) await settle();
      }
      return done.value;
    })());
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

  /** Delete an entity of the case, and how to bring that very one back. */
  function gone(at, id) {
    let group = null;
    return {
      go: async () => { group = (await api.del(`${at.case}/entities/${id}`))?.trash ?? null; },
      back: async () => { if (group) await restoreGroup(at.id, group); },
    };
  }

  /** File a new person, unit, account, place…: `{ type, label, attrs }`. Answers the entity. */
  function addEntity({ type, label, attrs = {} }) {
    return act(`Added ${label}`, async (at) => {
      const entity = await api.post(`${at.case}/entities`, { type, label, attrs });
      const trip = gone(at, entity.id);
      return { value: entity, undo: trip.go, redo: trip.back };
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

  async function fileLink(at, { type, from, to, nature = null, confidence = null }) {
    const link = await api.post(`${at.case}/links`, { from_id: from, to_id: to, type, ...(nature ? { nature } : {}) });
    if (confidence === null) return link;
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

  /** Tie two entities with no date: `{ type, from, to, nature?, confidence? }`. Answers the link. */
  function tie(link) {
    return act('Tied two cards', async (at) => {
      const filed = await fileLink(at, link);
      return {
        value: filed,
        undo: () => api.del(`${at.case}/links/${nowId(filed.id)}`),
        redo: async () => { const last = nowId(filed.id); renamed.set(last, (await fileLink(at, link)).id); },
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
      return { value: entity, undo: trip.go, redo: trip.back };
    });
  }

  /** Change a statement: any of `say`'s fields, by the names the route takes. */
  function patchClaim(id, patch) {
    const now = known.scene.statements.find((claim) => claim.id === id) ?? {};
    const was = {
      statement: now.label, when: now.when?.raw ?? null, value: now.value ?? null, count: now.count ?? null, condition: now.condition ?? null,
      ends: Boolean(now.when && now.when.start === null), confidence: now.confidence ?? null, method: now.method ?? null, verbatim: now.verbatim ?? null, status: now.status ?? 'confirmed',
      states: now.states, about: now.about ? [now.about] : [], joins: now.joins ? [now.joins] : [], at: now.at ? [now.at] : [], cites: [...(now.cites ?? [])],
    };
    const before = Object.fromEntries(Object.keys(patch).map((key) => [key, was[key] ?? null]));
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
    let id = merge;
    await act(label, async () => ({
      undo: async () => {
        await api.post(`${at.case}/merges/${encodeURIComponent(id)}/undo`);
        if (!still(at)) return;
        // both back where they were, whatever moved since
        const { people } = wall.spec;
        for (const one of [survivor, other]) if (before.people.cards[one]) people.cards[one] = before.people.cards[one];
        people.lines = before.people.lines;
        people.groups = before.people.groups;
        autosave.schedule();
      },
      redo: async () => { id = (await api.post(`${at.case}/entities/${encodeURIComponent(survivor)}/merge`, { other })).merge; },
    }));
  }

  /** Delete an entity or a statement from the case, to its Trash. */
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

  return {
    get state() { return wall; },
    /** `readFacts` of the scene: what `lib/wall/day.js` answers from, and what is drawn. */
    get facts() { return facts; },
    /** The same with what the case says of things that are not on the wall, by name (`readKnown`): for the card and the gaps. */
    get known() { return known; },
    /** The day the wall is read at, as a number. */
    get day() { return day; },
    get saving() { return autosave.state; },
    get canUndo() { return wall.undos.length > 0; },
    get canRedo() { return wall.redos.length > 0; },
    /** What Undo and Redo would take, in words. */
    get undoLabel() { return wall.undos.at(-1)?.label ?? ''; },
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
    enter, refresh, open, create, rename, copy, rescue, remove, leave, closing, reload, hold, keepThumb,
    retrySave: () => autosave.flush(),
    edit, look, undo, redo, act, together,
    addEntity, patchEntity, tie, patchTie, untie, say, patchClaim, drop, joined,
    pick,
    pickMany(ids) { wall.sel = null; wall.many = [...ids]; },
  };
}
