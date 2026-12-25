import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import WORDS from './echelonWords.json';
import { ECHELONS } from './echelon.js';
import { SIDES } from './spec.js';
import { ARMS, armLabel, blend, SIDE_COLOURS, symbolMarkup, symbolPaint, symbolSvg, unitKind, weights } from './symbols.js';

const PAINT = { line: 'L', ground: 'G', sign: 'S', cut: 'C' };
const draw = (what) => symbolMarkup(what, PAINT);
const CONTRACT = 'infantry mechanized motorized armour recon artillery rocket airdefence antitank engineer drone aviation naval airborne special supply signal medical police command'.split(' ');

describe('unit symbols', () => {
  it('knows every arm of the case, and reads words for each', () => {
    expect(ARMS.map(({ key }) => key).sort()).toEqual([...CONTRACT].sort());
    expect(Object.keys(WORDS.arms.words).sort()).toEqual([...CONTRACT].sort());
  });

  it.each(SIDES.map(({ id }) => id))('draws every arm its own way in a %s frame', (side) => {
    const seen = new Set([draw({ side })]);
    for (const { key } of ARMS) seen.add(draw({ side, arm: key }));
    expect(seen.size).toBe(ARMS.length + 1);
    for (const markup of seen) expect(markup).not.toMatch(/NaN|undefined/);
  });

  it('gives every size its own sign, and none to a size it does not know', () => {
    const signs = new Set(ECHELONS.map(({ key }) => draw({ side: 'friend', echelon: key })));
    expect(signs.size).toBe(ECHELONS.length);
    expect(draw({ side: 'friend', echelon: 'Night shift' })).toBe(draw({ side: 'friend' }));
    expect(draw({ side: 'friend', echelon: 'Bde' })).toBe(draw({ side: 'friend', echelon: 'brigade' }));
  });

  it('dashes a frame that is not sure and bars a unit that is gone', () => {
    expect(draw({ side: 'hostile', sure: false })).toContain('stroke-dasharray');
    expect(draw({ side: 'hostile' })).not.toContain('stroke-dasharray');
    expect(draw({ side: 'hostile', gone: true })).toContain('stroke="C"');
  });

  it('draws an unknown side, arm or size rather than nothing', () => {
    expect(draw({ side: 'pirate', arm: 'cavalry-on-wheels', echelon: 'horde' })).toBe(draw({}));
  });

  it('keeps its lines over a pixel wide when small', () => {
    for (const size of [16, 20, 24, 48, 200]) {
      const pixels = size / 192;
      expect(weights(size).frame * pixels).toBeGreaterThan(1.2);
      expect(weights(size).mark * pixels).toBeGreaterThan(1);
    }
    expect(weights(200).frame).toBeLessThan(weights(20).frame);
  });

  it('writes a file that stands alone, with nothing of what was typed in it', () => {
    const svg = symbolSvg({ side: 'friend', arm: 'armour', echelon: '"><script>x</script> brigade', size: 64, theme: 'light' });
    expect(svg).toContain('xmlns="http://www.w3.org/2000/svg"');
    expect(svg).toContain(SIDE_COLOURS.light.friend);
    expect(svg).not.toMatch(/var\(|script/);
    const tags = (pattern) => (svg.match(pattern) ?? []).length;
    expect(tags(/<[a-z][^>]*[^/]>/g)).toBe(tags(/<\/[a-z]+>/g));
  });

  it('has the colours of the page in the file', () => {
    const css = readFileSync(fileURLToPath(new URL('../../app.css', import.meta.url)), 'utf8');
    const light = css.slice(css.indexOf(":root[data-theme='light'] {"));
    for (const { id } of SIDES) {
      expect(css.slice(0, css.indexOf(":root[data-theme='light'] {"))).toContain(`--side-${id}: ${SIDE_COLOURS.dark[id]};`);
      expect(light.slice(0, light.indexOf('\n}'))).toContain(`--side-${id}: ${SIDE_COLOURS.light[id]};`);
    }
    expect(blend('#ffffff', '#000000', 0.5)).toBe('#808080');
    expect(symbolPaint('pirate').line).toBe(SIDE_COLOURS.dark.unknown);
  });

  it('says what a unit is', () => {
    expect([unitKind('mechanized', 'bn'), unitKind(null, 'Bde'), unitKind('armour', null), unitKind(null, 'Night shift'), unitKind(null, null)]).toEqual([
      'Mechanized infantry battalion', 'Brigade', 'Armour', 'Night shift', '',
    ]);
    expect(armLabel('nope')).toBe('');
  });
});
