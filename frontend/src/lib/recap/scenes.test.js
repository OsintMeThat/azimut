import { describe, expect, it } from 'vitest';
import world from '../plate/world.json';
import { crosses, overlaps } from './page.js';
import { MOST_SCENES, pictureShape, scenesPlan } from './scenes.js';
import { FURNITURE, cluster, covered, measure, place } from './plan.fixture.js';

/** The map with its scenes: a picture of each place round it, tied to its spot, nothing over anything. */

const WIDE = { width: 1280, height: 720 };
const TALL = { width: 720, height: 1280 };
const pictures = (places, size = WIDE) => new Map(places.map((one) => [one.number, size]));
const plan = (places, held = pictures(places), more = {}) => scenesPlan(places, { measure, furniture: FURNITURE, creditTop: 30, world, pictures: held, ...more });

describe('the pictures', () => {
  it.each([1, 2, 3, 4, 5, 6])('stand round the map, each tied to its place, for %i', (count) => {
    const places = cluster(count, 15.9, 45.17, 0.02);
    const laid = plan(places);
    expect(laid.pictures.map((one) => one.number).sort()).toEqual(places.map((one) => one.number));
    expect(covered(laid)).toEqual([]);
    for (const one of laid.pictures) {
      const dot = laid.dots.find((each) => each.number === one.number);
      expect(one.tie[1]).toEqual([dot.x, dot.y]);
      expect([one.label.number, one.label.time]).toEqual([String(one.number), '0:10–0:20']);
      expect(one.box.w / one.box.h).toBeCloseTo(16 / 9, 1);
      expect(one.box.w).toBeGreaterThanOrEqual(190);
    }
    // their lines never cross
    laid.pictures.forEach((one, i) => laid.pictures.slice(i + 1).forEach((other) => expect(crosses(...one.tie, ...other.tie)).toBe(false)));
    // no picture over a dot
    for (const dot of laid.dots) for (const one of laid.pictures) expect(overlaps(dot.box, one.box)).toBe(false);
  });

  it('work for two places on one spot', () => {
    const laid = plan([place(1, 15.9, 45.17), place(2, 15.9, 45.17)]);
    expect(laid.pictures).toHaveLength(2);
    expect(covered(laid)).toEqual([]);
    expect(laid.dots[0].x).toBe(laid.dots[1].x);
  });

  it('take the footage\'s shape, an upright one held to 4:5 and an odd one out cut to the others\'', () => {
    expect(pictureShape([WIDE, WIDE, TALL])).toBeCloseTo(16 / 9, 5);
    expect(pictureShape([TALL, TALL])).toBe(0.8);
    expect(pictureShape([{ width: 3000, height: 1000 }])).toBeCloseTo(16 / 9, 5);
    expect(pictureShape([])).toBeCloseTo(16 / 9, 5);
    const places = cluster(3, 15.9, 45.17, 0.02);
    const laid = plan(places, pictures(places, TALL));
    expect(laid.pictures[0].box.w / laid.pictures[0].box.h).toBeCloseTo(0.8, 1);
    expect(covered(laid)).toEqual([]);
  });

  it('leave a place with none its dot and its label', () => {
    const places = cluster(3, 15.9, 45.17, 0.02);
    const held = pictures(places);
    held.delete(2);
    const laid = plan(places, held);
    expect(laid.pictures.map((one) => one.number).sort()).toEqual([1, 3]);
    expect(laid.labels.map((one) => [one.number, one.time])).toEqual([['2', '0:10–0:20']]);
    expect(covered(laid)).toEqual([]);
    // and none at all is the map with its labels
    const bare = plan(places, new Map());
    expect(bare.pictures).toEqual([]);
    expect(bare.labels).toHaveLength(3);
    expect(covered(bare)).toEqual([]);
  });

  it('are at most six', () => {
    expect(MOST_SCENES).toBe(6);
  });
});

it('points at the nearest town on the ground its pictures leave, clear of them', () => {
  const places = cluster(4, 15.9, 45.17, 0.02);
  const towns = [{ name: 'West', lat: 15.92, lon: 44.6, population: 1000, country: 'Yemen' }];
  const laid = plan(places, pictures(places, TALL), { towns });
  expect(laid.pictures.some((one) => one.box.x < 200)).toBe(true);
  expect(laid.pointers.map((one) => one.label)).toEqual(['West 60 km']);
  expect(covered(laid)).toEqual([]);
});

it('goes no closer on one spot than says something of the ground round it, nor than its imagery', () => {
  const one = [place(1, 15.9, 45.17)];
  expect(plan(one).view.zoom).toBeGreaterThan(13);
  expect(plan(one).view.zoom).toBeLessThan(18);
  expect(plan(one, undefined, { depth: () => 14 }).view.zoom).toBeLessThan(plan(one).view.zoom);
});

it('joins the places in the video\'s order when asked', () => {
  const places = cluster(3, 15.9, 45.17, 0.02);
  expect(plan(places).line).toBeNull();
  expect(plan([places[2], places[0], places[1]], undefined, { line: true }).line).toHaveLength(3);
});
