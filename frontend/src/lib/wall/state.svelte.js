/**
 * The open wall: its layout, the part of the case it shows, the day it is read at, and what
 * was last done to it.
 *
 * Two kinds of change, one Undo. `edit` changes the layout, which this wall owns and saves by
 * itself a moment later. The acts under "the case" write facts through the routes every other
 * tool uses, then read the scene again: a tie drawn here is the case's, on every wall and in
 * the Graph. Both push how to take themselves back, and an act that fails leaves nothing.
 */
import { api } from '../api.js';
import { createAutosave } from '../autosave.svelte.js';
import { restoreGroup } from '../trash.js';
import { reloadCaseSoon, toast } from '../state.svelte.js';
import { dayOf, heldAt, isoOf, nameAt, readFacts, STATES, today } from './day.js';
import { emptySpec, fullSpec, sceneAsk } from './spec.js';
import { sentence } from './words.js';

const EMPTY = { entities: {}, links: [], statements: [], sources: {}, outside: {} };
/** A copy no later change reaches. */
const plain = (value) => structuredClone($state.snapshot(value));
/** How far Undo goes back. */
const KEPT = 100;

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
    /** 'idle' | 'opening' | 'ready' | 'gone' */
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
  const day = $derived(wall.peek ?? dayOf(wall.spec.day) ?? today());

  let revision = null;
  let asked = 0;
  const base = () => `/api/cases/${encodeURIComponent(wall.caseId)}/walls`;
  const caseBase = () => `/api/cases/${encodeURIComponent(wall.caseId)}`;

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

  // -- saving -------------------------------------------------------------------------

  const autosave = createAutosave({
    write: async () => {
      if (!wall.name) return;
      const at = { caseId: wall.caseId, name: wall.name };
      const saved = await api.post(base(), { title: wall.title, name: wall.name, revision, spec: plain(wall.spec) });
      if (wall.caseId === at.caseId && wall.name === at.name) revision = saved.revision;
    },
  });

  // -- opening ------------------------------------------------------------------------

  function letGo() {
    asked += 1;
    Object.assign(wall, { name: null, title: '', spec: emptySpec(), scene: EMPTY, status: 'idle', error: '', sel: null, many: [], peek: null, undos: [], redos: [] });
    revision = null;
  }

  async function open(name) {
    await autosave.flush();
    letGo();
    const turn = asked;
    wall.status = 'opening';
    try {
      const saved = await api.get(`${base()}/${encodeURIComponent(name)}`);
      if (turn !== asked) return;
      wall.name = saved.name;
      wall.title = saved.title;
      wall.spec = fullSpec(saved.spec);
      revision = saved.revision;
      await reload();
      if (turn === asked) wall.status = 'ready';
    } catch (e) {
      if (turn !== asked) return;
      wall.status = e.status === 404 ? 'gone' : 'idle';
      wall.error = e.message;
    }
  }

  /** The facts again, after an act here or elsewhere. What is on screen stays until they come. */
  let reading = 0;
  async function reload() {
    const turn = ++reading;
    const { caseId, name } = wall;
    const scene = await api.post(`${base()}/scene`, sceneAsk(wall.spec));
    if (turn === reading && wall.caseId === caseId && wall.name === name) wall.scene = { ...EMPTY, ...scene };
  }

  /** A new wall, kept in the case at once: `{ title, view }`, and `spec` to start from. */
  async function create({ title = 'Wall', view = 'people', spec = null } = {}) {
    await autosave.flush();
    const saved = await api.post(base(), { title, spec: spec ?? emptySpec(view) });
    await open(saved.name);
    await refresh();
    return saved.name;
  }

  async function rename(title) {
    const wanted = title.trim();
    if (!wall.name || !wanted || wanted === wall.title) return;
    await autosave.flush();
    const saved = await api.post(base(), { title: wanted, name: wall.name, revision, spec: plain(wall.spec) });
    Object.assign(wall, { name: saved.name, title: saved.title });
    revision = saved.revision;
    await refresh();
  }

  async function copy(name = wall.name) {
    await autosave.flush();
    const saved = await api.post(`${base()}/${encodeURIComponent(name)}/duplicate`);
    await open(saved.name);
    await refresh();
  }

  async function remove(name = wall.name) {
    if (name === wall.name) autosave.cancel();
    const answer = await api.del(`${base()}/${encodeURIComponent(name)}`);
    if (name === wall.name) letGo();
    await refresh();
    return answer;
  }

  async function leave() {
    await autosave.flush();
    letGo();
  }

  // -- undo ---------------------------------------------------------------------------

  function did(entry) {
    wall.undos = [...wall.undos.slice(1 - KEPT), entry];
    wall.redos = [];
  }

  let turning = Promise.resolve();
  function step(from, to, way) {
    turning = turning.then(async () => {
      const entry = wall[from].at(-1);
      if (!entry) return;
      wall[from] = wall[from].slice(0, -1);
      try {
        await entry[way]();
        wall[to] = [...wall[to], entry];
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

  function putSpec(spec) {
    const before = scope(wall.spec);
    wall.spec = spec;
    autosave.schedule();
    if (scope(spec) !== before) return reload();
    return Promise.resolve();
  }

  /**
   * Change the layout: `edit('Moved a card', (spec) => { … })`. The edits of one gesture given
   * the same `gather` are one step of Undo. Answers once the scene covers what the edit added.
   */
  function edit(label, change, { gather = null } = {}) {
    const before = plain(wall.spec);
    const after = plain(wall.spec);
    change(after);
    if (JSON.stringify(before) === JSON.stringify(after)) return Promise.resolve();
    const last = wall.undos.at(-1);
    if (gather && last?.gather === gather) {
      last.after = after;
    } else {
      const entry = { label, gather, before, after, undo: () => putSpec(entry.before), redo: () => putSpec(entry.after) };
      did(entry);
    }
    return putSpec(after);
  }

  /** What is looked at rather than arranged (the camera, the reading, what is shown): saved, not undone. */
  function look(change) {
    const spec = plain(wall.spec);
    change(spec);
    void putSpec(spec);
  }

  // -- the case -----------------------------------------------------------------------

  /**
   * Run one act on the case, read the scene again, and remember how to take it back. `go`
   * answers `{ value, undo, redo }`; an act of several writes is one step of Undo.
   */
  async function act(label, go) {
    const done = await go();
    did({ label, undo: async () => { await done.undo(); await settle(); }, redo: async () => { await done.redo(); await settle(); } });
    await settle();
    return done.value;
  }
  async function settle() {
    reloadCaseSoon();
    await reload();
  }

  /** Delete an entity of the case, and how to bring that very one back. */
  function gone(id) {
    let group = null;
    return {
      go: async () => { group = (await api.del(`${caseBase()}/entities/${id}`))?.trash ?? null; },
      back: async () => { if (group) await restoreGroup(wall.caseId, group); },
    };
  }

  /** File a new person, unit, account, place…: `{ type, label, attrs }`. Answers the entity. */
  function addEntity({ type, label, attrs = {} }) {
    return act(`Added ${label}`, async () => {
      const entity = await api.post(`${caseBase()}/entities`, { type, label, attrs });
      const trip = gone(entity.id);
      return { value: entity, undo: trip.go, redo: trip.back };
    });
  }

  /** Change an entity's name or fields: `patchEntity(id, { label?, attrs? })`, an attr null to clear it. */
  function patchEntity(id, patch) {
    const now = wall.scene.entities[id];
    const before = {};
    if ('label' in patch) before.label = now?.label;
    if (patch.attrs) before.attrs = Object.fromEntries(Object.keys(patch.attrs).map((key) => [key, now?.attrs?.[key] ?? null]));
    return act(`Edited ${now?.label ?? 'a card'}`, async () => {
      const put = (body) => api.patch(`${caseBase()}/entities/${id}`, body);
      return { value: await put(patch), undo: () => put(before), redo: () => put(patch) };
    });
  }

  async function fileLink({ type, from, to, nature = null, confidence = null }) {
    const link = await api.post(`${caseBase()}/links`, { from_id: from, to_id: to, type });
    const said = {};
    if (nature) said.nature = nature;
    if (confidence !== null) said.confidence = confidence;
    return Object.keys(said).length ? api.patch(`${caseBase()}/links/${link.id}`, said) : link;
  }

  /** Tie two entities with no date: `{ type, from, to, nature?, confidence? }`. Answers the link. */
  function tie(link) {
    return act('Tied two cards', async () => {
      let held = await fileLink(link);
      return { value: held, undo: () => api.del(`${caseBase()}/links/${held.id}`), redo: async () => { held = await fileLink(link); } };
    });
  }

  /** Change an undated tie: `{ type?, nature?, confidence?, status? }`. */
  function patchTie(id, patch) {
    const now = wall.scene.links.find((link) => link.id === id) ?? {};
    const before = Object.fromEntries(Object.keys(patch).map((key) => [key, now[key] ?? null]));
    return act('Edited a tie', async () => {
      const put = (body) => api.patch(`${caseBase()}/links/${id}`, body);
      return { value: await put(patch), undo: () => put(before), redo: () => put(patch) };
    });
  }

  function untie(id) {
    const now = plain(wall.scene.links.find((link) => link.id === id));
    return act('Removed a tie', async () => {
      let held = id;
      const drop = () => api.del(`${caseBase()}/links/${held}`);
      await drop();
      return { undo: async () => { held = (await fileLink(now)).id; }, redo: drop };
    });
  }

  /** The body a statement is filed with, and the sentence it reads as when none is given. */
  function claimBody({ states, about, joins = null, at = null, value = null, label = null, cites = [], ...rest }) {
    const target = STATES[states].target === 'value' ? value : joins ?? at;
    const known = wall.scene.entities;
    const who = nameAt(facts, about, day) || known[about]?.label || '';
    const what = STATES[states].target === 'value' ? value : known[target]?.label ?? rest.targetLabel ?? '';
    const { targetLabel: _name, ...fields } = rest;
    return {
      statement: (label ?? sentence(states, who, what, rest)).slice(0, 300),
      states,
      about: [about],
      joins: joins ? [joins] : [],
      at: at ? [at] : [],
      cites,
      ...(value === null ? {} : { value }),
      ...Object.fromEntries(Object.entries(fields).filter(([, given]) => given !== null && given !== undefined)),
    };
  }

  /**
   * State a dated or a sourced fact: `{ states, about, joins | at | value, when, count, condition,
   * confidence, cites, method, verbatim, contradicts }`. No other end says there is none from
   * that day. `when` is one day (from then on) or `A/B` (between the two). Answers the claim.
   */
  function say(statement) {
    const { contradicts = [], ...said } = statement;
    const body = claimBody(said);
    return act(body.statement, async () => {
      const { entity } = await api.post(`${caseBase()}/timeline/claims`, body);
      for (const id of contradicts) await fileLink({ type: 'contradicts', from: entity.id, to: id });
      const trip = gone(entity.id);
      return { value: entity, undo: trip.go, redo: trip.back };
    });
  }

  /** Change a statement: any of `say`'s fields, by the names the route takes. */
  function patchClaim(id, patch) {
    const now = wall.scene.statements.find((claim) => claim.id === id) ?? {};
    const was = {
      statement: now.label, when: now.when?.raw ?? null, value: now.value ?? null, count: now.count ?? null, condition: now.condition ?? null,
      confidence: now.confidence ?? null, method: now.method ?? null, verbatim: now.verbatim ?? null, status: now.status ?? 'confirmed',
      states: now.states, about: now.about ? [now.about] : [], joins: now.joins ? [now.joins] : [], at: now.at ? [now.at] : [], cites: [...(now.cites ?? [])],
    };
    const before = Object.fromEntries(Object.keys(patch).map((key) => [key, was[key] ?? null]));
    return act('Edited a statement', async () => {
      const put = (body) => api.patch(`${caseBase()}/timeline/claims/${id}`, body);
      return { value: await put(patch), undo: () => put(before), redo: () => put(patch) };
    });
  }

  /** Delete an entity or a statement from the case, to its Trash. */
  function drop(id, label = 'Deleted') {
    return act(label, async () => {
      const trip = gone(id);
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
    /** `readFacts` of the scene: what `lib/wall/day.js` answers from. */
    get facts() { return facts; },
    /** The day the wall is read at, as a number. */
    get day() { return day; },
    get saving() { return autosave.state; },
    get canUndo() { return wall.undos.length > 0; },
    get canRedo() { return wall.redos.length > 0; },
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
    refresh, open, create, rename, copy, remove, leave, reload,
    retrySave: () => autosave.flush(),
    edit, look, undo, redo, act,
    addEntity, patchEntity, tie, patchTie, untie, say, patchClaim, drop,
    pick,
    pickMany(ids) { wall.sel = null; wall.many = [...ids]; },
  };
}
