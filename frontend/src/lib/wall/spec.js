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
      /** Cards that are only the wall's: `[{ id, kind: 'note' | 'theory', text, x, y, w }]` */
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
    },
    family: { roots: [], folds: {} },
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

/** What the server is asked to read for a wall: its cards, its forces, its family. */
export function sceneAsk(spec) {
  return {
    members: Object.keys(spec.people.cards),
    roots: [...new Set([...spec.orbat.roots, ...spec.orbat.loose])],
    family: [...spec.family.roots],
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
