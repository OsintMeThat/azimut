import { describe, expect, it } from 'vitest';
import { placeLabels } from './labels.js';
import { overlaps, through } from './page.js';

/** Where labels go: beside their dot when there is room, on a leader when there is not, over nothing. */

const BOUNDS = { x: 0, y: 0, w: 1600, h: 900 };
const dot = (x, y) => ({ x: x - 11, y: y - 11, w: 22, h: 22 });
const item = (id, x, y) => ({ id, anchor: dot(x, y), w: 170, h: 38, slip: 38 });
const lay = (items, more = {}) => placeLabels(items, { bounds: BOUNDS, dots: items.map((one) => ({ id: one.id, box: one.anchor })), ...more });

describe('a label', () => {
  it('stands at the right of its dot, no leader needed', () => {
    const { labels, clear } = lay([item('a', 400, 400)]);
    expect(labels).toEqual([{ id: 'a', box: { x: 419, y: 381, w: 170, h: 38 }, flip: false, leader: null }]);
    expect(clear).toBe(true);
  });

  it('turns round against the right edge, its number still next to its dot', () => {
    const [label] = lay([item('a', 1500, 400)]).labels;
    expect(label.flip).toBe(true);
    expect(label.box.x + label.box.w).toBe(1500 - 19);
  });

  it('keeps off what is already laid on the page', () => {
    const taken = [{ x: 415, y: 300, w: 300, h: 200 }];
    const [label] = lay([item('a', 400, 400)], { taken }).labels;
    expect(overlaps(label.box, taken[0])).toBe(false);
  });

  it('stands off on a leader where its neighbours leave no room, and covers no dot and no other label', () => {
    // nine dots 45 pixels apart: no nine labels fit beside them
    const items = Array.from({ length: 9 }, (_, i) => item(`p${i}`, 700 + (i % 3) * 45, 400 + Math.floor(i / 3) * 45));
    const { labels, clear } = lay(items);
    expect(clear).toBe(true);
    expect(labels.some((one) => one.leader)).toBe(true);
    labels.forEach((one, i) => {
      labels.slice(i + 1).forEach((other) => expect(overlaps(one.box, other.box), `${one.id} ${other.id}`).toBe(false));
      items.forEach((other) => expect(overlaps(one.box, other.anchor), `${one.id} on ${other.id}`).toBe(false));
      if (one.leader) labels.forEach((other) => other !== one && expect(through(...one.leader, other.box)).toBe(false));
    });
  });

  it('never ends beside another place\'s dot while a spot nearer its own is free', () => {
    // twelve places along a road, its line drawn, the mark in the corner over the last two
    const road = [[130, 764], [277, 650], [354, 577], [503, 553], [649, 551], [726, 526], [875, 452], [1021, 337], [1098, 224], [1248, 151], [1393, 128], [1470, 126]];
    const items = road.map(([x, y], i) => ({ ...item(`p${i + 1}`, x, y), w: i > 8 ? 201 : 187 }));
    const { labels, clear } = lay(items, {
      bounds: { x: 14, y: 14, w: 1572, h: 872 }, lines: road.slice(1).map((to, i) => [road[i], to]), taken: [{ x: 1498, y: 20, w: 82, h: 28 }],
    });
    expect(clear).toBe(true);
    const away = (box, [x, y]) => Math.hypot(Math.max(0, box.x - x, x - box.x - box.w), Math.max(0, box.y - y, y - box.y - box.h));
    const strays = labels.flatMap((one, i) => road.flatMap((other, j) => (i !== j && away(one.box, other) <= away(one.box, road[i]) ? [`${one.id} by p${j + 1}`] : [])));
    expect(strays).toEqual([]);
  });

  it('says so when there is no room at all, and is left out where nothing fits the bounds', () => {
    expect(lay([item('a', 400, 400)], { taken: [BOUNDS] }).clear).toBe(false);
    const tight = placeLabels([item('a', 30, 30)], { bounds: { x: 0, y: 0, w: 60, h: 60 } });
    expect(tight.labels[0].box).toBeNull();
    expect(tight.clear).toBe(false);
  });

  it('answers the same for the same places', () => {
    const items = Array.from({ length: 6 }, (_, i) => item(`p${i}`, 600 + i * 40, 420 + (i % 2) * 30));
    expect(lay(items)).toEqual(lay(items));
  });
});
