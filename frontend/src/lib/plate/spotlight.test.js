import { describe, expect, it } from 'vitest';
import world from './world.json';
import { countryAt, countryNames, shadeOf, spotlightShape } from './spotlight.js';

const holds = (rings, [x, y]) => rings.some((ring) => {
  let hit = false;
  for (let index = 0, last = ring.length - 1; index < ring.length; last = index, index += 1) {
    const [xi, yi] = ring[index];
    const [xj, yj] = ring[last];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
});
const SEVASTOPOL = [33.6, 44.6];
const GOLAN = [35.75, 33.0];
const GAZA = [34.467, 31.502];
const LAAYOUNE = [-13.2, 27.15];

describe('one country lit on a map', () => {
  it('names the country under a point, and none at sea or in a disputed area', () => {
    expect(countryAt(world, 30.52, 50.45)).toBe('Ukraine');
    expect(countryAt(world, 2.35, 48.86)).toBe('France');
    expect(countryAt(world, ...SEVASTOPOL)).toBe('Ukraine');
    expect(countryAt(world, ...GOLAN)).toBe('Syria');
    expect(countryAt(world, ...GAZA)).toBe('Palestine');
    expect(countryAt(world, ...LAAYOUNE)).toBe('');
    expect(countryAt(world, -30, 30)).toBe('');
    expect(countryNames(world)).toContain('Ukraine');
    expect(countryNames(world)).toEqual([...countryNames(world)].sort((a, b) => a.localeCompare(b)));
  });

  it('lights Crimea and the Donbas with Ukraine, whole, and never with Russia', () => {
    const ukraine = spotlightShape(world, 'Ukraine');
    expect(ukraine.half).toEqual([]);
    for (const spot of [SEVASTOPOL, [37.8, 48.0], [39.31, 48.57]]) {
      expect(holds(ukraine.lit, spot)).toBe(true);
      expect(holds(spotlightShape(world, 'Russia').lit, spot)).toBe(false);
    }
  });

  it('lights the Golan with Syria and Gaza with Palestine, whole, and neither with Israel', () => {
    for (const [name, spot] of [['Syria', GOLAN], ['Palestine', GAZA]]) {
      expect(spotlightShape(world, name).half).toEqual([]);
      expect(holds(spotlightShape(world, name).lit, spot), name).toBe(true);
      expect(holds(spotlightShape(world, 'Israel').lit, spot), name).toBe(false);
    }
    expect(holds(spotlightShape(world, 'Palestine').lit, [35.2, 31.9])).toBe(true);
  });

  it('leaves Western Sahara half lit whether Morocco or Mauritania is lit: neither in nor out', () => {
    for (const name of ['Morocco', 'Mauritania']) {
      expect(holds(spotlightShape(world, name).half, LAAYOUNE), name).toBe(true);
    }
    // a country far from any disputed area has none half lit
    expect(spotlightShape(world, 'Portugal').half).toEqual([]);
    expect(spotlightShape(world, 'Atlantis')).toBeNull();
  });

  it('darkens the rest toward black or fades it toward the paper, within bounds', () => {
    expect(shadeOf({ mode: 'dark', dim: 0.5 }, '#f7f4ee')).toEqual({ colour: '#000000', strength: 0.5 });
    expect(shadeOf({ mode: 'fade', dim: 2 }, '#f7f4ee')).toEqual({ colour: '#f7f4ee', strength: 0.9 });
    expect(shadeOf({}).strength).toBe(0.55);
  });
});
