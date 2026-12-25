/**
 * What is done to a People wall's layout, as changes to its spec: none of it touches the case.
 */
import { frameOf } from './peopleCards.js';

/** How far a card may be drawn out of its group before it leaves it. */
const LEASH = 56;
let made = 0;
/** An id for what is only the wall's. */
export const ownId = (prefix) => `${prefix}_${Date.now().toString(36)}${(made++ % 1296).toString(36).padStart(2, '0')}${Math.random().toString(36).slice(2, 6)}`;

const freeOf = (spec, id) => spec.people.free.find((card) => card.id === id);

/** Set cards down: `spots` is `Map(id → { x, y })`. One moved by hand is no longer the app's to move. */
export function moveTo(spec, spots, { auto = false } = {}) {
  for (const [id, { x, y }] of spots) {
    const at = { x: Math.round(x), y: Math.round(y) };
    const free = freeOf(spec, id);
    if (free) Object.assign(free, at);
    else spec.people.cards[id] = auto ? { ...at, auto: true } : at;
  }
}

/** Take cards off the wall, and with a note or a theory the lines drawn to it. */
export function takeOff(spec, ids) {
  const { people } = spec;
  const gone = new Set(ids);
  for (const id of gone) delete people.cards[id];
  people.free = people.free.filter((card) => !gone.has(card.id));
  people.lines = people.lines.filter((line) => !gone.has(line.from) && !gone.has(line.to));
  people.groups = people.groups.map((group) => ({ ...group, of: group.of.filter((id) => !gone.has(id)) })).filter((group) => group.of.length);
}

/** Frame some cards together: each leaves the group it was in. Answers the group's id. */
export function groupUp(spec, ids, name = 'Group') {
  const { people } = spec;
  const taken = new Set(ids);
  people.groups = people.groups.map((group) => ({ ...group, of: group.of.filter((id) => !taken.has(id)) })).filter((group) => group.of.length);
  const id = ownId('grp');
  people.groups.push({ id, name, of: [...ids], tint: null });
  return id;
}

const centre = (box) => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 });
const within = ({ x, y }, box, air) => x > box.x - air && x < box.x + box.w + air && y > box.y - air && y < box.y + box.h + air;

/**
 * Each group's frame: `[{ id, name, tint, ids, x, y, w, h, joins }]`. While cards are held, the
 * frame says what letting go would do: one brought into it joins, one of its own drawn well out
 * of it leaves. `joins` is whether a newcomer is over it.
 */
export function frames(groups, boxes, held = new Set()) {
  const out = [];
  for (const { id, name, tint, of } of groups) {
    const own = of.filter((card) => boxes.has(card));
    const stay = own.filter((card) => !held.has(card));
    let ids = own;
    let joins = false;
    if (held.size && stay.length) {
      const frame = frameOf(stay.map((card) => boxes.get(card)));
      const mine = new Set(own);
      const over = [...held].filter((card) => boxes.has(card) && within(centre(boxes.get(card)), frame, mine.has(card) ? LEASH : 0));
      joins = over.some((card) => !mine.has(card));
      ids = [...stay, ...over];
    }
    const frame = frameOf(ids.map((card) => boxes.get(card)));
    if (frame) out.push({ id, name, tint, ids, joins, ...frame });
  }
  return out;
}

/** What the frames said while cards were held, kept: who is in which group now. */
export function regroup(spec, shown) {
  const now = new Map(shown.map((frame) => [frame.id, frame.ids]));
  for (const group of spec.people.groups) {
    const ids = now.get(group.id);
    // a member whose entity is in the Trash is not drawn, and keeps its place
    if (ids && (ids.length !== group.of.length || ids.some((id) => !group.of.includes(id)))) group.of = [...ids, ...group.of.filter((id) => !(id in spec.people.cards) && !freeOf(spec, id))];
  }
}

/** Draw a line of the wall's own. One to a theory is read from the card to it. */
export function drawLine(spec, { from, to, text = '', side = 0 }) {
  const theory = (id) => freeOf(spec, id)?.kind === 'theory';
  const [a, b] = theory(from) && !theory(to) ? [to, from] : [from, to];
  const id = ownId('lin');
  spec.people.lines.push({ id, from: a, to: b, text, side });
  return id;
}
