import { describe, expect, it } from 'vitest';
import { asScored, cleanTogether, FOUND_BOX_M, radiusStep, radiusText, RADIUS_STEPS, togetherCards, togetherRequest } from './together.js';

describe('a pattern', () => {
  it('keeps its things (how many only of a thing counted one by one), a radius within bounds and the pairs between things it holds', () => {
    const kept = cleanTogether({
      items: [
        { id: 'p1', kind: 'worship', at_least: 1 },
        { id: 'p2', kind: 'tower', tag: 'man_made=water_tower', at_least: 3, mapped: 'maybe', off: true },
        { id: 'p2', kind: 'road', at_least: 4 },
        { kind: 'castle' },
      ],
      radius_m: 99999,
      pairs: [
        { a: 'p1', b: 'p2', within_m: 150 },
        { a: 'p1', b: 'p9', within_m: 100 },
      ],
    });
    expect(kept.items).toEqual([
      { id: 'p1', kind: 'worship', mapped: 'auto' },
      { id: 'p2', kind: 'tower', tag: 'man_made=water_tower', at_least: 3, mapped: 'maybe', off: true },
      { id: 'p3', kind: 'road', mapped: 'auto' },
    ]);
    expect(kept.radius_m).toBe(5000);
    expect(kept.pairs).toEqual([{ a: 'p1', b: 'p2', within_m: 150 }]);
  });

  it('is asked with the things switched on and the pairs between them', () => {
    const kept = cleanTogether({ items: [{ id: 'p1', kind: 'worship' }, { id: 'p2', kind: 'tower', off: true }, { id: 'p3', kind: 'road' }], radius_m: 400, pairs: [{ a: 'p1', b: 'p2', within_m: 100 }, { a: 'p1', b: 'p3', within_m: 200 }] });
    expect(togetherRequest(kept)).toEqual({
      items: [
        { id: 'p1', kind: 'worship', mapped: 'auto' },
        { id: 'p3', kind: 'road', mapped: 'auto' },
      ],
      radius_m: 400,
      pairs: [{ a: 'p1', b: 'p3', within_m: 200 }],
    });
  });

  it('answers as a score does: each spot’s things read as its clues', () => {
    const read = asScored({ radius_m: 400, spots: [{ items: [{ id: 'p1', state: 'found' }] }], all_but_one: [{ lat: 1, lon: 2 }] });
    expect(read.spots[0]).toMatchObject({ clues: [{ id: 'p1', state: 'found' }], within_m: 400 });
    expect(read.all_but_one[0].within_m).toBe(400);
    expect(asScored(null)).toBeNull();
  });

  it('says its radius in metres or kilometres, on a slider fine near and coarse far', () => {
    expect(radiusText(500)).toBe('500 m');
    expect(radiusText(1500)).toBe('1.5 km');
    expect(RADIUS_STEPS[radiusStep(480)]).toBe(500);
  });
});

describe('looking closer at a pattern’s place', () => {
  it('asks after each thing switched on, those not found first in a disk of the radius, those found in a box where the map has them', () => {
    const spots = [{ lat: 16.18, lon: 44.78, within_m: 400, clues: [{ id: 'p1', state: 'found', at: [16.181, 44.781] }, { id: 'p2', state: 'against' }] }];
    const items = [{ id: 'p1', kind: 'worship' }, { id: 'p2', kind: 'tower' }, { id: 'p3', kind: 'road', off: true }];
    const cards = togetherCards(spots, items);
    expect(cards.map((card) => [card.clue, card.found, card.polygon.length])).toEqual([
      ['p2', false, 36],
      ['p1', true, 4],
    ]);
    const [disk, box] = cards;
    expect(disk.centre).toEqual([16.18, 44.78]);
    // the disk spans the radius each way, the box the size a building is checked at
    expect((disk.bbox[2] - disk.bbox[0]) * 111_195).toBeCloseTo(800, -1);
    expect((box.bbox[2] - box.bbox[0]) * 111_195).toBeCloseTo(FOUND_BOX_M, -1);
    expect(togetherCards(spots, items, { most: 1 })).toHaveLength(1);
    // a place one short asks after the thing it lacks alone
    expect(togetherCards([{ lat: 16.18, lon: 44.78, within_m: 400, ids: ['p1'] }], items).map((card) => card.clue)).toEqual(['p1']);
  });
});

