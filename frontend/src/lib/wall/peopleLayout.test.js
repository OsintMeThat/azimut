import { describe, expect, it } from 'vitest';
import { around, touch } from './camera.svelte.js';
import { coreOf } from './peopleCards.js';
import { spread, tidy } from './peopleLayout.js';
import { along, curve, detours, lanes, seats, wordRoom } from './peopleTies.js';

const card = (id, x = 0, y = 0, w = 128, h = 156) => ({ id, shape: 'person', x, y, w, h });
const apart = (boxes) => boxes.every((a, i) => boxes.every((b, j) => i >= j || !touch(a, b, 0)));

describe('tidying a wall', () => {
  it('leaves what was placed by hand, and puts the rest round it with nothing over anything', () => {
    const cards = [card('hand', 400, 200), ...Array.from({ length: 12 }, (_, i) => card(`c${i}`))];
    const ties = Array.from({ length: 9 }, (_, i) => ({ from: 'hand', to: `c${i}` }));
    const to = tidy(cards, ties, new Set(cards.slice(1).map((one) => one.id)));
    expect(to.has('hand')).toBe(false);
    expect(to.size).toBe(12);
    const boxes = cards.map((one) => ({ ...one, ...to.get(one.id) }));
    expect(apart(boxes)).toBe(true);
    const first = boxes.find((box) => box.id === 'c0');
    expect(Math.hypot(first.x - 400, first.y - 200)).toBeLessThan(1400);
    // tied to nothing: in rows under the rest
    expect(to.get('c10').y).toBe(to.get('c11').y);
  });

  it('gives the same drawing twice, whatever the order the cards come in', () => {
    const cards = Array.from({ length: 8 }, (_, i) => card(`c${i}`));
    const ties = [{ from: 'c0', to: 'c1' }, { from: 'c1', to: 'c2' }, { from: 'c0', to: 'c3' }];
    const all = new Set(cards.map((one) => one.id));
    expect(Object.fromEntries(tidy(cards, ties, all))).toEqual(Object.fromEntries(tidy([...cards].reverse(), ties, all)));
  });

  it('lies flat, tied cards close enough to be read together', () => {
    const cards = Array.from({ length: 13 }, (_, i) => card(`c${i}`));
    const ties = Array.from({ length: 12 }, (_, i) => ({ from: `c${Math.floor(i / 2)}`, to: `c${i + 1}` }));
    const to = tidy(cards, ties, new Set(cards.map((one) => one.id)));
    const boxes = cards.map((one) => ({ ...one, ...to.get(one.id) }));
    expect(apart(boxes)).toBe(true);
    const whole = around(boxes);
    expect(whole.w).toBeGreaterThan(whole.h);
    // the whole of it still legible in a window 1366 px wide
    expect(Math.min(1300 / whole.w, 540 / whole.h)).toBeGreaterThan(0.5);
  });

  it('sets what has nothing to do with the rest beside it, not far away', () => {
    const cards = Array.from({ length: 12 }, (_, i) => card(`c${i}`));
    const ties = Array.from({ length: 6 }, (_, i) => ({ from: `c${2 * i}`, to: `c${2 * i + 1}` }));
    const to = tidy(cards, ties, new Set(cards.map((one) => one.id)));
    const boxes = cards.map((one) => ({ ...one, ...to.get(one.id) }));
    expect(apart(boxes)).toBe(true);
    const whole = around(boxes);
    expect(Math.min(1300 / whole.w, 540 / whole.h)).toBeGreaterThan(0.6);
  });

  it('leaves the words of every tie clear of every card', () => {
    const said = ['lives at', 'keeper of maps at', 'seen 14 Nov 2025, 19:52', 'married to, 2009 to 2018', 'uses', 'bought maps from', 'works at', 'friend of', 'drew maps at, 2011 to 2016', 'owns', 'leads', 'knows'];
    const shapes = [['person', 128, 156], ['place', 130, 122], ['organization', 208, 64], ['account', 188, 46]];
    const cards = Array.from({ length: 13 }, (_, i) => { const [shape, w, h] = shapes[i % 4]; return { ...card(`c${String(i).padStart(2, '0')}`, 0, 0, w, h), shape, entity: { label: 'Archive building' } }; });
    const ties = said.map((words, i) => ({ key: `t${i}`, from: cards[i < 9 ? 0 : i - 6].id, to: cards[i + 1].id, words, confidence: 3, waiting: false }));
    const to = tidy(cards, ties, new Set(cards.map((one) => one.id)));
    const boxes = new Map(cards.map((one) => [one.id, { ...one, ...to.get(one.id) }]));
    expect(apart([...boxes.values()])).toBe(true);
    const laneOf = lanes(ties);
    const bends = detours(ties, boxes, laneOf);
    const routes = ties.map((tie) => ({ key: tie.key, tie, ...curve(coreOf(boxes.get(tie.from)), coreOf(boxes.get(tie.to)), laneOf.get(tie.key) + (bends.get(tie.key) ?? 0)) }));
    const share = seats(routes, [...boxes.values()], ({ tie }) => wordRoom(tie));
    const covering = routes.filter((route) => {
      const at = along(route, share.get(route.key));
      const { w, h } = wordRoom(route.tie);
      return [...boxes.values()].some((box) => touch(box, { x: at.x - w / 2, y: at.y - h / 2, w, h }, 0));
    });
    expect(covering.map((route) => route.tie.words)).toEqual([]);
    const whole = around([...boxes.values()]);
    expect(Math.min(1300 / whole.w, 540 / whole.h)).toBeGreaterThan(0.45);
  });

  it('gives the words their room beside a card that was placed by hand', () => {
    const cards = [card('hand', 400, 200), card('new', 400, 200)];
    const at = tidy(cards, [{ from: 'hand', to: 'new', words: 'married to, 2009 to 2018', confidence: 3, waiting: false }], new Set(['new'])).get('new');
    const { w, h } = wordRoom({ words: 'married to, 2009 to 2018', confidence: 3, waiting: false });
    const [aside, above] = [Math.max(at.x - 528, 400 - at.x - 128), Math.max(at.y - 356, 200 - at.y - 156)];
    expect(aside >= w || above >= h).toBe(true);
  });

  it('moves nothing when nothing may move', () => {
    expect(tidy([card('a')], [], new Set()).size).toBe(0);
  });

  it('pushes the free one away from the fixed one', () => {
    const [a, b] = spread([card('a', 0, 0), card('b', 10, 10)], new Set(['a']), 20);
    expect([a.x, a.y]).toEqual([0, 0]);
    expect(touch(a, b, 19)).toBe(false);
  });
});
