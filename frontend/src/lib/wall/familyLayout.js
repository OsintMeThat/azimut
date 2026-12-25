/**
 * Where everybody of a family is drawn: people in rows by generation, partners side by side,
 * children under their parents, lines between.
 *
 * Two people who are a couple, or the parents of the same child, stand together as one knot; a
 * knot keeps its children under it, those of one partner beside those of the next, so that half
 * brothers and sisters read at a glance. The rows are filled by walking down the family from its
 * oldest, which keeps a tree free of crossings; then each knot slides toward its children and its
 * parents without ever passing another. The years change nothing of it: somebody not born yet
 * leaves their place empty.
 */
export const PERSON = Object.freeze({ w: 208, h: 78 });
const GAP = Object.freeze({ couple: 92, beside: 34, family: 74, row: 58, lane: 11 });
/** How far under a parent alone stands the mark of the other one nobody knows. */
const UNKNOWN = 20;

const middle = (list) => (Math.min(...list) + Math.max(...list)) / 2;
const sum = (list) => list.reduce((total, value) => total + value, 0);

/** Who stands together, in what order: `Map(person → [person])`, one list to a knot. */
function knotsOf(people, unions, kidsOf) {
  const own = new Map([...people].map((id) => [id, [id]]));
  /** Whether a knot stands over another, by its children and all who stand beside them: the two cannot share a row. */
  const over = (top, low) => {
    const down = new Set([top]);
    for (const knot of down) for (const id of knot) for (const kid of kidsOf.get(id) ?? []) down.add(own.get(kid));
    return down.has(low);
  };
  // a couple before two parents nothing else ties, so that a couple is never the one pulled apart
  for (const union of [...unions].sort((a, b) => Number(Boolean(b.tie)) - Number(Boolean(a.tie)))) {
    if (!union.b) continue;
    const [left, right] = [own.get(union.a), own.get(union.b)];
    if (left === right) continue;
    if (over(left, right) || over(right, left)) continue;
    const joined = join(left, right, union);
    for (const id of joined) own.set(id, joined);
  }
  return own;
}

/** Two knots as one, the two who are together side by side: somebody with two partners stands between them. */
function join(left, right, { a, b }) {
  const [one, other] = left.includes(a) ? [left, right] : [right, left];
  const near = one[0] === a ? [...one].reverse() : one;
  const far = other.at(-1) === b ? [...other].reverse() : other;
  return [...near, ...far];
}

/** The row of each knot: children under parents, and a knot nobody is above right over its children. */
function rowsOf(knots, unions, own) {
  const down = new Map(knots.map((knot) => [knot, new Set()]));
  const up = new Map(knots.map((knot) => [knot, new Set()]));
  for (const { a, b, kids } of unions) {
    for (const parent of [a, b]) {
      if (!parent) continue;
      for (const { id } of kids) {
        if (own.get(id) === own.get(parent)) continue;
        down.get(own.get(parent)).add(own.get(id));
        up.get(own.get(id)).add(own.get(parent));
      }
    }
  }
  const row = new Map();
  const walking = new Set();
  const deep = (knot) => {
    if (row.has(knot)) return row.get(knot);
    // a ring of parents is refused by the case; a knot met again on its way up is cut there
    if (walking.has(knot)) return 0;
    walking.add(knot);
    const at = up.get(knot).size ? 1 + Math.max(...[...up.get(knot)].map(deep)) : 0;
    walking.delete(knot);
    row.set(knot, at);
    return at;
  };
  knots.forEach(deep);
  for (const knot of [...knots].sort((a, b) => row.get(b) - row.get(a))) {
    const kids = [...down.get(knot)];
    // a child with nobody of their own follows wherever the parents go: it holds them in no row
    const placed = kids.filter((kid) => down.get(kid).size || up.get(kid).size > 1);
    if (kids.length) row.set(knot, Math.max(row.get(knot), Math.min(...(placed.length ? placed : kids).map((kid) => row.get(kid))) - 1));
  }
  for (const knot of [...knots].sort((a, b) => row.get(a) - row.get(b))) {
    if (!down.get(knot).size && up.get(knot).size) row.set(knot, 1 + Math.max(...[...up.get(knot)].map((parent) => row.get(parent))));
  }
  return { row, down, up };
}

/** Where each of a row goes, as near as can be to where it would be (`want`), its order and its air kept. */
export function settleRow(items) {
  // those that want to be in each other's place share one offset: what is left between them is their widths
  const pools = [];
  const before = [];
  let width = 0;
  for (const { want, weight, w, gap } of items) {
    before.push(width);
    pools.push({ sum: (want - width) * weight, weight, count: 1 });
    while (pools.length > 1 && pools.at(-2).sum / pools.at(-2).weight > pools.at(-1).sum / pools.at(-1).weight) {
      const last = pools.pop();
      for (const key of ['sum', 'weight', 'count']) pools.at(-1)[key] += last[key];
    }
    width += w + gap;
  }
  return pools.flatMap(({ sum: total, weight, count }) => Array(count).fill(total / weight)).map((offset, i) => offset + before[i]);
}

/**
 * `{ cards: Map(id → { id, x, y, w, h, row }), unions: [{ …union, points, mid, unknown }], lines:
 * [{ id, kind: 'couple' | 'child' | 'other', from, to, points, … }], box }`.
 *
 *   people   who is drawn, in the order they are met (`Set` or list)
 *   unions   `readUnions`' couples and their children; one of them left out of `people` is `away`,
 *            which is not a parent nobody knows
 *   others   who else is said to be a parent
 *   order    `(a, b)` sorting brothers and sisters, eldest first
 */
export function layoutFamily({ people, unions, others = [], order = () => 0 }) {
  const all = new Set(people);
  if (!all.size) return { cards: new Map(), lines: [], unions: [], box: null };
  const drawn = unions
    .map((union) => ({ ...union, kids: union.kids.filter((kid) => all.has(kid.id)).sort((x, y) => order(x.id, y.id)) }))
    .map((union) => (union.b && !all.has(union.b) ? { ...union, b: null, tie: null, away: true } : !all.has(union.a) && all.has(union.b) ? { ...union, a: union.b, b: null, tie: null, away: true } : union))
    .filter((union) => all.has(union.a) && (union.kids.length || (union.b && union.tie)));
  const kidsOf = new Map();
  for (const { a, b, kids } of drawn) for (const parent of [a, b]) if (parent) kidsOf.set(parent, [...(kidsOf.get(parent) ?? []), ...kids.map((kid) => kid.id)]);
  const own = knotsOf(all, drawn, kidsOf);
  const knots = [...new Set(own.values())];
  const { row, down, up } = rowsOf(knots, drawn, own);
  const byPerson = new Map();
  for (const union of drawn) for (const id of [union.a, union.b]) if (id) byPerson.set(id, [...(byPerson.get(id) ?? []), union]);
  const parentsOf = new Map();
  for (const union of drawn) for (const kid of union.kids) parentsOf.set(kid.id, union);

  // -- the order in each row, met by walking down from the oldest ------------------------------

  const rows = Array.from({ length: Math.max(...row.values()) + 1 }, () => []);
  const met = new Set();
  const face = (knot, from) => {
    // the one we came by stands on the side we came from, a partner with parents drawn here on the other
    const at = knot.findIndex((id) => parentsOf.get(id) && own.get(parentsOf.get(id).a) === from);
    const kin = (list) => list.filter((id) => parentsOf.get(id)).length;
    const aside = at - (knot.length - 1) / 2;
    if (aside > 0 || (!aside && kin(knot.slice(0, at)) > kin(knot.slice(at + 1)))) knot.reverse();
  };
  const unionsOf = (knot) => {
    const place = new Map(knot.map((id, i) => [id, i]));
    const mid = (union) => (place.get(union.a) + (union.b && place.has(union.b) ? place.get(union.b) : place.get(union.a) + 0.1)) / 2;
    return [...new Set(knot.flatMap((id) => byPerson.get(id) ?? []))].sort((x, y) => mid(x) - mid(y));
  };
  const walk = (knot, from = null) => {
    if (met.has(knot)) return;
    met.add(knot);
    if (from) face(knot, from);
    rows[row.get(knot)].push(knot);
    // whoever married into another family drawn here stands last, next to it: no line then crosses theirs
    const tied = (kid) => Number([...up.get(own.get(kid.id))].some((above) => above !== knot));
    for (const union of unionsOf(knot)) for (const kid of [...union.kids].sort((x, y) => tied(x) - tied(y))) walk(own.get(kid.id), knot);
    for (const above of up.get(knot)) walk(above);
  };
  const oldest = [...knots].sort((a, b) => row.get(a) - row.get(b) || down.get(b).size - down.get(a).size);
  /** The oldest over whoever the wall started from come first: the family is read from there. */
  const start = (knot, seen = new Set()) => {
    for (const above of up.get(knot)) if (!seen.has(above)) return start(above, seen.add(above));
    return knot;
  };
  walk(start(own.get([...all][0])));
  const families = [knots.filter((knot) => met.has(knot))];
  for (const knot of oldest) {
    if (met.has(knot)) continue;
    const before = new Set(met);
    walk(knot);
    families.push(knots.filter((each) => met.has(each) && !before.has(each)));
  }
  const family = new Map(families.flatMap((list, i) => list.map((knot) => [knot, i])));

  // a brother or a sister known by words alone, with nobody of their own, stands next to who they
  // are said to be one of rather than at the end of the row, and "Parents unknown" near them
  for (const { a: ghost, kids } of drawn.filter((union) => union.ghost)) {
    const alone = ({ id }) => own.get(id).length === 1 && !byPerson.has(id);
    const sibling = kids.find((kid) => !alone(kid));
    const loners = kids.filter(alone).map(({ id }) => own.get(id));
    if (!sibling || !loners.length) continue;
    const knot = own.get(sibling.id);
    const before = knot.indexOf(sibling.id) < (knot.length - 1) / 2;
    const beside = (moved, near) => {
      const at = row.get(moved[0]);
      const rest = rows[at].filter((each) => !moved.includes(each));
      const places = rest.flatMap((each, i) => (near.has(each) ? [i] : []));
      if (places.length) rows[at] = rest.toSpliced(before ? places[0] : places.at(-1) + 1, 0, ...moved);
    };
    beside(loners, new Set([knot]));
    beside([own.get(ghost)], new Set([...up.get(knot)].filter((above) => above !== own.get(ghost))));
  }

  // -- across ----------------------------------------------------------------------------------

  /** Where each of a knot stands in it. */
  const spots = new Map();
  const wide = new Map();
  for (const knot of knots) {
    let x = 0;
    knot.forEach((id, i) => {
      spots.set(id, x);
      const tied = knot[i + 1] && (byPerson.get(id) ?? []).some((union) => union.a === knot[i + 1] || union.b === knot[i + 1]);
      x += PERSON.w + (i < knot.length - 1 ? (tied ? GAP.couple : GAP.beside) : 0);
    });
    wide.set(knot, x);
  }
  const at = new Map();
  const beside = ({ a, b }) => own.get(a) === own.get(b) && Math.abs(own.get(a).indexOf(a) - own.get(a).indexOf(b)) === 1;
  /** Where the line down to a couple's children leaves from. */
  const stem = (union) => {
    const knot = own.get(union.a);
    const left = at.get(knot);
    if (!union.b) return left + spots.get(union.a) + PERSON.w / 2;
    if (own.get(union.b) !== knot) return (left + spots.get(union.a) + at.get(own.get(union.b)) + spots.get(union.b) + PERSON.w) / 2;
    if (beside(union)) return left + (spots.get(union.a) + spots.get(union.b) + PERSON.w) / 2;
    // two who do not stand side by side: the line leaves from the one at the end, clear of who is between
    const outer = [union.a, union.b].find((id) => id === knot[0] || id === knot.at(-1)) ?? union.b;
    return left + spots.get(outer) + PERSON.w / 2;
  };
  const center = (id) => at.get(own.get(id)) + spots.get(id) + PERSON.w / 2;
  const gapAfter = (list, i) => (list[i + 1] && family.get(list[i + 1]) !== family.get(list[i]) ? GAP.family : GAP.beside);
  for (const list of rows) {
    let x = 0;
    list.forEach((knot, i) => {
      at.set(knot, x);
      x += wide.get(knot) + gapAfter(list, i);
    });
  }
  const slide = (list, wishes) => {
    const items = list.map((knot, i) => {
      const pulls = wishes(knot);
      return { w: wide.get(knot), gap: gapAfter(list, i), want: at.get(knot) + (pulls.length ? sum(pulls) / pulls.length : 0), weight: pulls.length ? 1 + pulls.length : 0.2 };
    });
    settleRow(items).forEach((x, i) => at.set(list[i], x));
  };
  const overKids = (knot) => unionsOf(knot).filter((union) => union.kids.length && own.get(union.a) === knot).map((union) => middle(union.kids.map((kid) => center(kid.id))) - stem(union));
  /** Where each child would stand about the middle of them all, were they as close as they can be: `Map(person → x)`. */
  const closest = new Map();
  for (const union of drawn) {
    const kids = union.kids.map((kid) => kid.id).sort((a, b) => at.get(own.get(a)) + spots.get(a) - at.get(own.get(b)) - spots.get(b));
    let x = 0;
    let last = null;
    const where = kids.map((id) => {
      if (last && last !== own.get(id)) x += wide.get(last) + GAP.beside;
      last = own.get(id);
      return x + spots.get(id);
    });
    kids.forEach((id, i) => closest.set(id, where[i] - middle(where)));
  }
  const underParents = (knot) => knot.filter((id) => parentsOf.get(id)).map((id) => stem(parentsOf.get(id)) + closest.get(id) - center(id));
  for (let pass = 0; pass < 14; pass++) {
    for (const list of [...rows].reverse()) slide(list, overKids);
    for (const list of rows) slide(list, underParents);
  }
  for (const list of [...rows].reverse()) slide(list, overKids);
  const left = Math.min(...at.values());
  for (const [knot, x] of at) at.set(knot, Math.round(x - left));

  // -- down, the lines between two rows each at a height of its own ------------------------------

  const buses = [];
  for (const union of drawn) {
    if (!union.kids.length) continue;
    const xs = [stem(union), ...union.kids.map((kid) => center(kid.id))];
    buses.push({ union, row: Math.max(...[union.a, union.b].filter(Boolean).map((id) => row.get(own.get(id)))), low: Math.min(...xs), high: Math.max(...xs) });
  }
  const said = others.filter((each) => all.has(each.parent) && all.has(each.child));
  for (const other of said) {
    const xs = [center(other.parent), center(other.child)];
    buses.push({ other, row: row.get(own.get(other.parent)), low: Math.min(...xs), high: Math.max(...xs) });
  }
  const lanes = rows.map(() => []);
  for (const bus of buses.sort((a, b) => Number(Boolean(a.other)) - Number(Boolean(b.other)) || a.low - b.low)) {
    const taken = lanes[bus.row];
    let lane = taken.findIndex((list) => list.every((each) => bus.low > each.high + 12 || bus.high < each.low - 12));
    if (lane < 0) lane = taken.push([]) - 1;
    taken[lane].push(bus);
    bus.lane = lane;
  }
  const tops = [];
  let y = 0;
  rows.forEach((list, i) => {
    tops.push(y);
    y += PERSON.h + GAP.row + Math.max(0, lanes[i].length - 1) * GAP.lane;
  });

  const cards = new Map();
  for (const id of all) cards.set(id, { id, x: at.get(own.get(id)) + spots.get(id), y: tops[row.get(own.get(id))], w: PERSON.w, h: PERSON.h, row: row.get(own.get(id)) });

  const lines = [];
  const couples = drawn.map((union) => {
    const a = cards.get(union.a);
    const b = union.b && cards.get(union.b);
    const [near, far] = b && b.x < a.x ? [b, a] : [a, b];
    const x = Math.round(stem(union));
    const side = b && beside(union);
    // two who are not side by side are tied under the cards between them
    const points = !b ? null : side ? [[near.x + near.w, a.y + a.h / 2], [far.x, a.y + a.h / 2]]
      : [[near.x + near.w / 2 + 14, near.y + near.h], [near.x + near.w / 2 + 14, Math.max(a.y, b.y) + PERSON.h + 13], [far.x + far.w / 2 - 14, Math.max(a.y, b.y) + PERSON.h + 13], [far.x + far.w / 2 - 14, far.y + far.h]];
    if (points) lines.push({ id: `couple ${union.id}`, kind: 'couple', from: near.id, to: far.id, points, union: union.id });
    return { ...union, points, mid: { x, y: side ? a.y + a.h / 2 : Math.max(a.y, b?.y ?? 0) + PERSON.h }, unknown: b || union.away ? null : { x, y: a.y + a.h + UNKNOWN } };
  });
  const byId = new Map(couples.map((union) => [union.id, union]));
  for (const { union, other, row: over, lane } of buses) {
    const level = tops[over] + PERSON.h + GAP.row / 2 + lane * GAP.lane;
    if (union) {
      const { mid } = byId.get(union.id);
      for (const kid of union.kids) {
        const to = cards.get(kid.id);
        lines.push({ ...kid, id: `child ${kid.id}`, kind: 'child', from: union.a, to: kid.id, points: [[mid.x, mid.y], [mid.x, level], [to.x + to.w / 2, level], [to.x + to.w / 2, to.y]], union: union.id });
      }
    } else {
      const [from, to] = [cards.get(other.parent), cards.get(other.child)];
      const lean = Math.sign(from.x - to.x) * 16 || 16;
      const start = from.x + from.w / 2 + Math.sign(to.x - from.x || 1) * 24;
      lines.push({ ...other, id: `other ${other.parent} ${other.child}`, kind: 'other', from: other.parent, to: other.child, points: [[start, from.y + from.h], [start, level], [to.x + to.w / 2 + lean, level], [to.x + to.w / 2 + lean, to.y]] });
    }
  }
  const right = Math.max(...[...cards.values()].map((card) => card.x + card.w));
  const bottom = Math.max(...[...cards.values()].map((card) => card.y + card.h));
  return { cards, lines, unions: couples, box: { x: 0, y: 0, w: right, h: bottom } };
}
