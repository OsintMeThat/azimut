import { describe, expect, it } from 'vitest';
import { wayBetween, weakestOf } from './peopleWay.js';

const tie = (key, from, to, confidence = 3, more = {}) => ({ key, id: key, kind: 'link', from, to, confidence, words: key, ...more });
const keys = (steps) => steps?.map((step) => step.tie.key) ?? null;

describe('the way between two cards', () => {
  it('takes the shortest way, walked in whichever direction its ties read', () => {
    const steps = wayBetween([tie('ab', 'a', 'b'), tie('cb', 'c', 'b'), tie('cd', 'c', 'd')], 'a', 'd');
    expect(steps.map(({ from, to }) => [from, to])).toEqual([['a', 'b'], ['b', 'c'], ['c', 'd']]);
  });

  it('prefers the surer of two ways as long', () => {
    expect(keys(wayBetween([tie('ab', 'a', 'b', 1), tie('bd', 'b', 'd', 3), tie('ac', 'a', 'c', 3), tie('cd', 'c', 'd', 2)], 'a', 'd'))).toEqual(['ac', 'cd']);
  });

  it('goes through nothing that ended, waits, was ruled out or is only the wall’s', () => {
    const ways = [tie('1', 'a', 'b', 3, { past: true }), tie('2', 'a', 'b', 0, { waiting: true }), tie('3', 'a', 'b', -1), tie('4', 'a', 'b', null, { kind: 'line' })];
    expect(wayBetween(ways, 'a', 'b')).toBe(null);
    expect(wayBetween([], 'a', 'a')).toBe(null);
  });

  it('names its weakest tie', () => {
    const steps = wayBetween([tie('ab', 'a', 'b', 0), tie('bc', 'b', 'c', 1), tie('cd', 'c', 'd', 3)], 'a', 'd');
    expect(weakestOf(steps)).toMatchObject({ tie: { key: 'bc' }, word: 'possible' });
    expect(weakestOf(steps.slice(0, 1)).word).toBe('not rated yet');
  });
});
