/**
 * What a wall keeps: which cards stand where and how it is shown, never a fact.
 *
 * People, units, ties and dated statements are the case's, read again each time, so a
 * correction shows on every wall holding them. `engine/walls.py` bounds and checks this shape.
 */

/** The three ways a wall is read. */
export const VIEWS = Object.freeze([
  { id: 'people', label: 'People', icon: 'user' },
  { id: 'orbat', label: 'Order of battle', icon: 'shield' },
  { id: 'family', label: 'Family tree', icon: 'tree' },
]);

/** Whose side a force is on, as this wall sees it: it decides a unit's frame and colour. */
export const SIDES = Object.freeze([
  { id: 'friend', label: 'Friendly' },
  { id: 'hostile', label: 'Hostile' },
  { id: 'neutral', label: 'Neutral' },
  { id: 'unknown', label: 'Unknown' },
]);

export function emptySpec(view = 'people') {
  return {
    view,
    /** The day the wall is read at, `YYYY-MM-DD`; null follows today. */
    day: null,
    people: {
      /** `{ [entity]: { x, y } }`: the cards put on the wall, by the case's own ids. */
      cards: {},
      /** `[{ id, name, of: [card or free id], tint }]` */
      groups: [],
      /**
       * Cards that are only the wall's: `[{ id, kind: 'note' | 'theory', text, x, y, w, state }]`,
       * a theory's `state` 'open' (or none), 'leading' or 'dropped'.
       */
      free: [],
      /** Lines that are only the wall's: `[{ id, from, to, text, side }]`, `side` 1 for, -1 against, 0 neither */
      lines: [],
      /** Ties of the case left undrawn here, by their id. */
      hidden: [],
    },
    orbat: {
      /** The forces shown, top units whose whole tree follows. */
      roots: [],
      sides: {},
      /** What the analyst folded (true) or opened (false); anything else follows the rule. */
      folds: {},
      /** Units left out of the drawing here. */
      hidden: [],
      /** Units with no parent put on this wall. */
      loose: [],
      /** The order of a parent's units where it was set by hand. */
      order: {},
      /** Notes of this wall: `[{ id, text, on }]`, `on` the unit or the force one is about, null for one apart. */
      notes: [],
    },
    /** Its notes too, `x` and `y` from the card one is `on`, or from the start of the tree. */
    family: { roots: [], folds: {}, notes: [] },
    /** `level` 'less' | 'usual' | 'all', `past` false to leave out what ended, `sure` the confidences left out. */
    show: {},
    camera: {},
  };
}

/** A stored wall with every part present, whatever an older or a trimmed one leaves out. */
export function fullSpec(spec) {
  const empty = emptySpec();
  const out = { ...empty, ...spec };
  for (const part of ['people', 'orbat', 'family']) out[part] = { ...empty[part], ...spec?.[part] };
  out.show = { ...spec?.show };
  out.camera = { ...spec?.camera };
  return out;
}

/**
 * What the server is asked to read for a wall: its cards, its forces, its family. A tree nobody
 * chose the start of is read from the cards (`seeds.js`), with all that stands under them or is
 * kin to them, while it is the one on screen.
 */
export function sceneAsk(spec) {
  const cards = Object.keys(spec.people.cards);
  const forces = [...new Set([...spec.orbat.roots, ...spec.orbat.loose])];
  return {
    members: cards,
    roots: forces.length || spec.view !== 'orbat' ? forces : [...cards],
    family: spec.family.roots.length || spec.view !== 'family' ? [...spec.family.roots] : [...cards],
  };
}

/** Whether nothing is on the wall yet, in the reading asked or in any. */
export function isBare(spec, view = null) {
  const bare = {
    people: !Object.keys(spec.people.cards).length && !spec.people.free.length,
    orbat: !spec.orbat.roots.length && !spec.orbat.loose.length,
    family: !spec.family.roots.length,
  };
  return view ? bare[view] : Object.values(bare).every(Boolean);
}

/**
 * What each reading of a wall of the list holds, by the row the server gives: `[{ view, count,
 * words }]`, the reading it opens in first and never one with nothing in it while another has.
 */
export function rowReadings(row) {
  const say = (count, one, many) => `${count} ${count === 1 ? one : many}`;
  const held = {
    people: [row.cards, 'card', 'cards'], orbat: [row.units, 'unit', 'units'], family: [row.family, 'person', 'people'],
  };
  const all = VIEWS.map((view) => ({ view, count: held[view.id][0] ?? 0, words: say(...held[view.id]) })).filter((one) => one.count > 0);
  const own = VIEWS.find((view) => view.id === row.view) ?? VIEWS[0];
  if (!all.length) return [{ view: own, count: 0, words: 'Empty' }];
  return [...all.filter((one) => one.view === own), ...all.filter((one) => one.view !== own)];
}

/**
 * A layout once some of its entities were made one with another: `moved` says what each is now.
 * A card the wall already held stands where it was, and takes the lines and groups of the other.
 */
export function followed(spec, moved) {
  const now = (id) => moved[id] ?? id;
  const list = (ids) => [...new Set((ids ?? []).map(now))];
  const keyed = (map, value = (it) => it) => {
    const out = {};
    for (const [id, one] of Object.entries(map ?? {})) if (!(now(id) in out) || !(id in moved)) out[now(id)] = value(one);
    return out;
  };
  const { people, orbat, family } = spec;
  const about = (notes) => (notes ?? []).map((note) => (note.on ? { ...note, on: now(note.on) } : note));
  return {
    ...spec,
    people: {
      ...people,
      cards: keyed(people.cards),
      groups: people.groups.map((group) => ({ ...group, of: list(group.of) })),
      // a line between the two has nothing left to join
      lines: people.lines.map((line) => ({ ...line, from: now(line.from), to: now(line.to) })).filter((line) => line.from !== line.to),
    },
    orbat: {
      ...orbat, roots: list(orbat.roots), hidden: list(orbat.hidden), loose: list(orbat.loose),
      sides: keyed(orbat.sides), folds: keyed(orbat.folds), order: keyed(orbat.order, list), notes: about(orbat.notes),
    },
    family: { ...family, roots: list(family.roots), folds: keyed(family.folds), notes: about(family.notes) },
  };
}
