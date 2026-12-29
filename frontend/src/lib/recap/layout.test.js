import { describe, expect, it } from 'vitest';
import world from '../plate/world.json';
import { project } from '../plate/geo.js';
import { PAGE, overlaps } from './page.js';
import { closest, fitView, groupWords, layLabels, loupeLinks, mapPlan, roundKm, together } from './layout.js';
import { FURNITURE, cluster, covered, measure, place } from './plan.fixture.js';

/** The recap map laid out: every place told apart, nothing over anything, and where in the world it is. */

const plan = (places, more = {}) => mapPlan(places, { measure, furniture: FURNITURE, creditTop: 30, world, ...more });
const numbers = (places) => places.map((one) => one.number);
// three places in a wadi, a kilometre and more apart
const APART = [place(1, 15.9, 45.17), place(2, 15.95, 45.2), place(3, 15.93, 45.11)];
// and three within 200 metres, two kilometres from the first
const TIGHT = [place(1, 15.9, 45.17), place(2, 15.914, 45.151), place(3, 15.915, 45.152), place(4, 15.9142, 45.1516)];

describe('the framing', () => {
  it('keeps every place inside its margins, as close as they allow', () => {
    const room = { left: 100, right: 200, top: 50, bottom: 150 };
    const view = fitView(APART, PAGE, room, 30);
    const at = APART.map((one) => project(view, PAGE, [one.lon, one.lat]));
    const [xs, ys] = [at.map(([x]) => x), at.map(([, y]) => y)];
    expect(Math.min(...xs)).toBeGreaterThanOrEqual(100 - 1e-3);
    expect(Math.max(...xs)).toBeLessThanOrEqual(1400 + 1e-3);
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(50 - 1e-3);
    expect(Math.max(...ys)).toBeLessThanOrEqual(750 + 1e-3);
    const filled = Math.max((Math.max(...xs) - Math.min(...xs)) / 1300, (Math.max(...ys) - Math.min(...ys)) / 700);
    expect(filled).toBeCloseTo(1, 4);
  });

  it('goes the short way round the 180th meridian', () => {
    const view = fitView([place(1, -16.8, 179.9), place(2, -16.9, -179.9)], PAGE, { left: 100, right: 100, top: 100, bottom: 100 }, 30);
    expect(Math.abs(view.lon)).toBeGreaterThan(179);
    expect(view.zoom).toBeGreaterThan(8);
    const laid = plan([place(1, -16.8, 179.9), place(2, -16.9, -179.9), place(3, -16.6, 179.6)]);
    expect(laid.dots.every((one) => one.x > 0 && one.x < PAGE.width)).toBe(true);
    expect(covered(laid)).toEqual([]);
  });

  it('goes no closer than its imagery holds pixels for', () => {
    expect(closest(17)).toBe(closest(19) - 2);
    expect(plan(cluster(3, 15.9, 45.1, 0.0001), { depth: () => 17 }).view.zoom).toBeLessThanOrEqual(closest(17));
  });
});

describe('the labels', () => {
  it('give every place its number and its time, a place with no time its number alone', () => {
    const laid = plan([...APART.slice(0, 2), place(3, 15.93, 45.11, '')]);
    expect(laid.labels.map((one) => [one.number, one.time])).toEqual([['1', '0:10–0:20'], ['2', '0:10–0:20'], ['3', '']]);
    expect(laid.labels[2].box.w).toBeLessThan(laid.labels[0].box.w);
    expect(laid.loupes).toEqual([]);
  });

  it.each([
    ['three apart', APART],
    ['three of four within 200 m', TIGHT],
    ['two 900 km apart', [place(1, 15.3, 44.2), place(2, 21.5, 49.6)]],
    ['twelve along a road', Array.from({ length: 12 }, (_, i) => place(i + 1, 48 + i * 0.019 + Math.sin(i) * 0.008, 37.5 + i * 0.052))],
    ['five within 40 m', cluster(5, 31.52, 34.44, 0.00012)],
    ['thirty in a town', cluster(30, 48.5, 38, 0.012)],
    ['on the edge of the poles', [place(1, 78.2, 15.6), place(2, 78.9, 11.9)]],
  ])('cover nothing: %s', (_, places) => {
    const laid = plan(places);
    expect(laid.clear).toBe(true);
    expect(covered(laid)).toEqual([]);
    // every place is on the map, and numbered on it or in a loupe
    expect(laid.dots).toHaveLength(places.length);
    const said = [...laid.labels.filter((one) => /^\d+$/.test(one.number)), ...laid.loupes.flatMap((one) => one.labels)].map((one) => Number(one.number));
    expect(said.sort((a, b) => a - b)).toEqual(numbers(places));
  });

  it('are numbers alone where so many places stand together that times leave no room', () => {
    const items = Array.from({ length: 9 }, (_, i) => ({
      id: `p${i}`, anchor: { x: 40 + (i % 3) * 70, y: 40 + Math.floor(i / 3) * 70, w: 22, h: 22 }, w: 170, h: 38, slip: 38, number: String(i + 1), time: '0:10–0:20',
    }));
    const where = (w, h) => ({ bounds: { x: 0, y: 0, w, h }, dots: items.map((one) => ({ id: one.id, box: one.anchor })) });
    const [tight, wide] = [layLabels(items, where(260, 260)), layLabels(items, where(900, 700))];
    expect([tight.clear, wide.clear]).toEqual([true, true]);
    expect(new Set(tight.labels.map((one) => one.time))).toEqual(new Set(['']));
    expect(tight.labels.map((one) => [one.number, one.box.w])).toEqual(items.map((one) => [one.number, 38]));
    expect(new Set(wide.labels.map((one) => one.time))).toEqual(new Set(['0:10–0:20']));
  });

  it('are numbers alone past forty places, laid out before a press is felt', () => {
    // in rows with room for a short time each
    const rows = (count) => Array.from({ length: count }, (_, i) => place(i + 1, 48 - Math.floor(i / 7) * 0.02, 38 + (i % 7) * 0.05, '0:01'));
    const times = (count) => plan(rows(count)).labels.filter((one) => one.time).length;
    expect(times(40)).toBe(40);
    expect(times(41)).toBe(0);
    // a road of places closer and closer, the slowest there is: half a minute before, a quarter of a second now
    const road = Array.from({ length: 150 }, (_, i) => place(i + 1, 48 + i * 0.004, 38 + (i ** 1.8) * 0.0016));
    const start = performance.now();
    const laid = plan(road);
    expect(performance.now() - start).toBeLessThan(4000);
    expect(new Set([...laid.labels.map((one) => one.number), ...laid.loupes.flatMap((one) => numbers(one.group)).map(String)]).size).toBeGreaterThanOrEqual(150);
  });

  it('answers the same map for the same places', () => {
    expect(plan(TIGHT)).toEqual(plan(TIGHT));
  });
});

describe('the loupes', () => {
  it('shows apart the places the map cannot, their spot outlined and numbered on it', () => {
    const laid = plan(TIGHT);
    expect(laid.loupes).toHaveLength(1);
    const [loupe] = laid.loupes;
    expect(numbers(loupe.group)).toEqual([2, 3, 4]);
    expect(loupe.view.zoom - laid.view.zoom).toBeGreaterThan(1.4);
    expect(loupe.labels.map((one) => one.number)).toEqual(['2', '3', '4']);
    // the main map says who is there, without their times
    expect(laid.labels.map((one) => [one.number, one.time])).toEqual([['1', '0:10–0:20'], ['2 · 3 · 4', '']]);
    for (const dot of laid.dots.filter((one) => one.small)) {
      expect(dot.x > loupe.spot.x && dot.x < loupe.spot.x + loupe.spot.w && dot.y > loupe.spot.y && dot.y < loupe.spot.y + loupe.spot.h).toBe(true);
    }
    expect(loupe.links).toHaveLength(2);
    expect(overlaps(loupe.spot, loupe.box)).toBe(false);
    // its own scale, shorter ground than the map's
    expect(loupe.scale.label).not.toBe(laid.scale.label);
  });

  it('is left out where the imagery goes no closer', () => {
    const laid = plan(TIGHT, { depth: () => 15 });
    expect(laid.loupes).toEqual([]);
    expect(laid.labels.map((one) => one.number)).toEqual(['1', '2', '3', '4']);
    expect(covered(laid)).toEqual([]);
  });

  it('is two at most, for the fullest groups, the others keeping their labels on the map', () => {
    const far = [...cluster(3, 15.9, 45.1, 0.0008), ...cluster(4, 16.05, 45.3, 0.0008, 4), ...cluster(2, 15.92, 45.45, 0.0008, 8)];
    const laid = plan(far);
    expect(laid.loupes.map((one) => numbers(one.group)).sort()).toEqual([[1, 2, 3], [4, 5, 6, 7]]);
    expect(laid.labels.map((one) => one.number)).toEqual(expect.arrayContaining(['8', '9']));
    expect(covered(laid)).toEqual([]);
  });

  it('says a group in few words', () => {
    const group = (...list) => groupWords(list.map((number) => ({ number })));
    expect(group(3, 2)).toBe('2 · 3');
    expect(group(4, 5, 6, 7, 8, 9)).toBe('4–9');
    expect(group(1, 3, 5, 7, 9, 11, 13)).toBe('1 · 3 · 5 · 7 · 9 +2');
  });

  it('ties two boxes by their outer corners, through neither', () => {
    const links = loupeLinks({ x: 800, y: 100, w: 60, h: 40 }, { x: 100, y: 400, w: 500, h: 300 });
    expect(links).toEqual([[[800, 100], [100, 400]], [[860, 140], [600, 700]]]);
  });

  it('groups the places that touch, one after the other', () => {
    const view = fitView(TIGHT, PAGE, { left: 100, right: 100, top: 100, bottom: 100 }, 30);
    expect(together(TIGHT, view).map(numbers)).toEqual([[1], [2, 3, 4]]);
  });

  it('shows whatever else stands on its ground: no place inside its frame is left out of it', () => {
    // 8 is far enough from the row of the six before it to be told apart, and still right over it
    const row = [place(1, 15.9, 45.17), ...Array.from({ length: 6 }, (_, i) => place(i + 2, 15.914, 45.15 + i * 0.00057)), place(8, 15.9153, 45.1514)];
    const near = plan(row);
    expect(together(row, near.view).map(numbers)).toEqual([[1], [2, 3, 4, 5, 6, 7], [8]]);
    expect(near.loupes.map((one) => numbers(one.group))).toEqual([[2, 3, 4, 5, 6, 7, 8]]);
    // a road of places closer and closer: no loupe takes them all, so its neighbours are in it as on the map
    const road = plan(Array.from({ length: 14 }, (_, i) => place(i + 1, 48 + i * 0.004, 38 + (i ** 1.8) * 0.0016)));
    for (const loupe of road.loupes) {
      for (const one of road.dots) {
        const inside = one.x > loupe.spot.x + 2 && one.x < loupe.spot.x + loupe.spot.w - 2 && one.y > loupe.spot.y + 2 && one.y < loupe.spot.y + loupe.spot.h - 2;
        if (inside && loupe.spot.w > 41) expect(loupe.dots.map((dot) => dot.number)).toContain(one.number);
      }
    }
    expect(covered(road)).toEqual([]);
  });
});

describe('the ground around', () => {
  const town = (name, lat, lon, population = 1000) => ({ name, lat, lon, population, country: 'Yemen' });

  it('names the towns on the map, the largest first, over nothing', () => {
    const laid = plan(APART, { towns: [town('Large', 15.915, 45.145), town('Beside', 15.916, 45.146), town('Small', 15.955, 45.125), town('Elsewhere', 40, 3)] });
    expect(laid.towns.map((one) => one.name)).toEqual(['Large', 'Small']);
    expect(laid.pointers).toEqual([]);
    expect(covered(laid)).toEqual([]);
  });

  it('points at the nearest ones when it holds none, and how far they are', () => {
    const laid = plan(APART, { towns: [town('North', 16.4, 45.17), town('West', 15.92, 44.6), town('Farther', 17.4, 45.17), town('Away', 20, 45)] });
    expect(laid.towns).toEqual([]);
    expect(laid.pointers.map((one) => one.label)).toEqual(['North 55 km', 'West 60 km']);
    // up is north, left is west
    expect(Math.sin(laid.pointers[0].angle)).toBeLessThan(-0.7);
    expect(Math.cos(laid.pointers[1].angle)).toBeLessThan(-0.7);
    expect(covered(laid)).toEqual([]);
    expect(plan(APART, { towns: [town('Away', 20, 45)] }).pointers).toEqual([]);
    expect(plan(APART, { towns: [town('Off', 16.85, 45.17)] }).pointers.map((one) => one.label)).toEqual(['Off 105 km']);
  });

  it('never points past a nearer town it does not say', () => {
    const said = (...towns) => plan(APART, { towns }).pointers.map((one) => one.label);
    // the largest first, as the gazetteer answers: the nearest is said, whatever its size
    expect(said(town('City', 15.92, 44.6, 900_000), town('North', 16.4, 45.17))).toEqual(['North 55 km', 'City 60 km']);
    // on the page under a label; the same way as the nearest: the one past it is not said
    const hidden = town('Hidden', APART[0].lat, APART[0].lon);
    expect(plan(APART, { towns: [hidden, town('Off', 16.4, 45.17)] })).toMatchObject({ towns: [], pointers: [] });
    expect(said(town('West', 15.92, 44.6), town('North', 16.4, 45.17), town('Beyond', 16.41, 45.17))).toEqual(['North 55 km']);
  });

  it('rounds a distance as people say it', () => {
    expect([400, 6400, 42_300, 63_000].map(roundKm)).toEqual(['1 km', '6 km', '42 km', '65 km']);
  });

  it('has a locator with the country named, and none without the world', () => {
    const laid = plan(APART);
    expect(laid.locator.names).toEqual(['Yemen']);
    expect(laid.locator.outline).toBeNull();
    expect(plan(APART, { world: null }).locator).toBeNull();
    // a map of half the country is outlined rather than dotted
    expect(plan([place(1, 13.2, 43.5), place(2, 17.5, 51.5)]).locator.outline).toHaveLength(4);
  });

  it('draws the line through the places in the video\'s order, on the map and in the loupe', () => {
    expect(plan(TIGHT).line).toBeNull();
    const laid = plan([TIGHT[2], TIGHT[0], TIGHT[1], TIGHT[3]], { line: true });
    const inOrder = [...laid.dots].sort((a, b) => a.number - b.number).map((one) => [one.x, one.y]);
    expect(laid.line).toEqual(inOrder);
    expect(laid.loupes[0].line).toHaveLength(4);
  });

  it('stands its scale on the side it is told, over the credit on the right', () => {
    const [left, right] = [plan(APART).scale, plan(APART, { scaleRight: true }).scale];
    expect(left.x).toBe(20);
    expect(right.x + right.length).toBeCloseTo(PAGE.width - 20, 6);
    expect(right.y).toBe(left.y - 30);
  });
});
