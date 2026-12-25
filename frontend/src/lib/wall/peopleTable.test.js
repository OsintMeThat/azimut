import { describe, expect, it } from 'vitest';
import { touch } from './camera.svelte.js';
import { coreOf, frameOf, sizeOf } from './peopleCards.js';
import { tidy } from './peopleLayout.js';
import { along, curve, detours, lanes } from './peopleTies.js';

/** A wall about one person: `h` tied to `round`, then what those are tied to. */
function about(round, others) {
  const shapes = new Map([['h', 'person'], ...round.map(([id, shape]) => [id, shape]), ...others.flatMap(([, to, shape]) => (shape ? [[to, shape]] : []))]);
  const cards = [...shapes].map(([id, shape]) => ({ id, shape, entity: { label: id }, x: 0, y: 0, ...sizeOf({ shape }) }));
  const tie = (from, to, words) => ({ key: `${from} ${to}`, from, to, words, confidence: 2, waiting: false });
  return { cards, ties: [...round.map(([id]) => tie('h', id, 'associated with')), ...others.map(([from, to]) => tie(from, to, 'works at'))] };
}
const many = (letter, count, shape) => Array.from({ length: count }, (_, i) => [`${letter}${i}`, shape]);
/** 37 around one, and a few tied to each other or to somebody else still. */
const crowd = () => about(
  [...many('p', 17, 'person'), ...many('o', 9, 'organization'), ...many('a', 6, 'account'), ...many('l', 5, 'place')],
  [['p0', 'p1'], ['p0', 'p2'], ['p3', 'o0'], ['p4', 'o0'], ['p5', 'o0'], ['p6', 'o1'], ['p7', 'o1'], ['p8', 'l0'], ['x0', 'p9'], ['x1', 'o2'], ['p10', 'x2', 'person'], ['o0', 'x3', 'place'], ['x4', 'l0'], ['p11', 'a0']].map(([from, to, shape]) => [from, to, shape]),
);
function withStrangers({ cards, ties }) {
  const known = new Set(cards.map((card) => card.id));
  for (const id of new Set(ties.flatMap(({ from, to }) => [from, to]))) if (!known.has(id)) cards.push({ id, shape: 'person', entity: { label: id }, x: 0, y: 0, ...sizeOf({ shape: 'person' }) });
  return { cards, ties };
}
function drawn({ cards, ties }, { groups = [], hand = {} } = {}) {
  const set = cards.map((card) => ({ ...card, ...hand[card.id] }));
  const to = tidy(set, ties, new Set(set.filter(({ id }) => !(id in hand)).map(({ id }) => id)), groups);
  const boxes = new Map(set.map((card) => [card.id, { ...card, ...to.get(card.id) }]));
  const laneOf = lanes(ties);
  const bends = detours(ties, boxes, laneOf);
  /** The ties whose line, as it is drawn, runs under a card that is none of its two. */
  const under = ties.filter((tie) => {
    const route = curve(coreOf(boxes.get(tie.from)), coreOf(boxes.get(tie.to)), laneOf.get(tie.key) + (bends.get(tie.key) ?? 0));
    return Array.from({ length: 40 }, (_, i) => along(route, i / 40)).some(({ x, y }) => [...boxes.values()].some((box) => box.id !== tie.from && box.id !== tie.to && x > box.x && x < box.x + box.w && y > box.y && y < box.y + box.h));
  });
  return { boxes, under, list: [...boxes.values()], to };
}
const apart = (list) => list.every((a, i) => list.slice(i + 1).every((b) => !touch(a, b, 0)));
const middle = (box) => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 });
const far = (a, b) => Math.hypot(middle(a).x - middle(b).x, middle(a).y - middle(b).y);
/** Whose card stands in the frame of a group it is not of. */
const intruders = (groups, boxes) => groups.flatMap(({ of }) => {
  const frame = frameOf(of.map((id) => boxes.get(id)));
  return [...boxes.values()].filter((box) => !of.includes(box.id) && touch(box, frame, 0)).map(({ id }) => id);
});

describe('a wall about one person', () => {
  it('sets them in the middle, and no line runs behind a card', () => {
    const { boxes, under, list } = drawn(withStrangers(crowd()));
    expect(apart(list)).toBe(true);
    expect(under).toEqual([]);
    const at = middle(boxes.get('h'));
    for (const side of [list.filter((box) => box.x > at.x), list.filter((box) => box.x + box.w < at.x), list.filter((box) => box.y > at.y), list.filter((box) => box.y + box.h < at.y)]) expect(side.length).toBeGreaterThan(5);
  });

  it('keeps those tied to each other side by side, and behind one what only that one is tied to', () => {
    const { boxes, list } = drawn(withStrangers(crowd()));
    const nearest = (id) => list.filter((box) => box.id !== id && box.id !== 'h').sort((a, b) => far(a, boxes.get(id)) - far(b, boxes.get(id))).slice(0, 5).map((box) => box.id);
    for (const [one, other] of [['p0', 'p1'], ['p0', 'p2'], ['p6', 'o1'], ['x0', 'p9'], ['x2', 'p10']]) expect(nearest(one), one).toContain(other);
    expect(far(boxes.get('x0'), boxes.get('h'))).toBeGreaterThan(far(boxes.get('p9'), boxes.get('h')));
  });

  it('gives the same drawing whatever the order the cards come in', () => {
    const wall = withStrangers(crowd());
    const turned = { cards: [...wall.cards].reverse(), ties: wall.ties };
    expect(Object.fromEntries(drawn(turned).to)).toEqual(Object.fromEntries(drawn(wall).to));
  });

  it('leaves what a hand placed, and brings the rest round it', () => {
    const wall = withStrangers(crowd());
    const one = drawn(wall, { hand: { p3: { x: 4000, y: -900 } } });
    expect(one.to.has('p3')).toBe(false);
    expect(apart(one.list)).toBe(true);
    expect(one.under).toEqual([]);
    expect(far(one.boxes.get('p3'), one.boxes.get('o0'))).toBeLessThan(900);
    const held = drawn(wall, { hand: { h: { x: 300, y: 200 }, p2: { x: 760, y: 200 } } });
    expect(apart(held.list)).toBe(true);
    expect(far(held.boxes.get('h'), held.boxes.get('p1'))).toBeLessThan(2200);
  });

  it('finds a card brought to it a place, and moves no other', () => {
    const wall = withStrangers(crowd());
    const { boxes } = drawn(wall);
    const hand = Object.fromEntries([...boxes.values()].filter(({ id }) => id !== 'p12').map(({ id, x, y }) => [id, { x, y }]));
    const { to, list } = drawn(wall, { hand });
    expect([...to.keys()]).toEqual(['p12']);
    expect(apart(list)).toBe(true);
  });
});

describe('the groups of a wall', () => {
  const groups = [
    { id: 'g1', name: 'Family', of: ['p0', 'p1', 'p2', 'p12'] },
    { id: 'g2', name: 'The archive', of: ['o0', 'p3', 'p4', 'p5', 'x3'] },
    { id: 'g3', name: 'Accounts', of: ['a0', 'a1', 'a2', 'a3', 'a4', 'a5'] },
    { id: 'g4', name: 'Homes', of: ['l0', 'l1', 'l2', 'l3', 'l4'] },
  ];

  it('stand each in its own frame, with nobody else in it', () => {
    const { boxes, under, list } = drawn(withStrangers(crowd()), { groups });
    expect(apart(list)).toBe(true);
    expect(intruders(groups, boxes)).toEqual([]);
    expect(under.length).toBeLessThan(3);
    // tied to one of the homes alone, it stands behind them
    expect(far(boxes.get('x4'), boxes.get('l0'))).toBeLessThan(700);
  });

  it('holds when the one in the middle is of a group too', () => {
    const own = [{ ...groups[0], of: ['h', ...groups[0].of] }, ...groups.slice(1)];
    const { boxes, list } = drawn(withStrangers(crowd()), { groups: own });
    expect(apart(list)).toBe(true);
    expect(intruders(own, boxes)).toEqual([]);
  });

  it('holds on a wall about nobody in particular, even of cards tied to nothing', () => {
    const cards = many('c', 12, 'person').map(([id, shape]) => ({ id, shape, entity: { label: id }, x: 0, y: 0, ...sizeOf({ shape }) }));
    const ties = [['c0', 'c4'], ['c4', 'c8'], ['c1', 'c2']].map(([from, to]) => ({ key: `${from}${to}`, from, to, words: 'friend of', confidence: 1, waiting: false }));
    const three = [{ of: ['c0', 'c1', 'c2'] }, { of: ['c4', 'c5'] }, { of: ['c9', 'c10', 'c11', 'gone'] }];
    const { boxes, list, to } = drawn({ cards, ties }, { groups: three });
    expect(to.size).toBe(12);
    expect(apart(list)).toBe(true);
    expect(intruders(three.map(({ of }) => ({ of: of.filter((id) => boxes.has(id)) })), boxes)).toEqual([]);
  });
});
