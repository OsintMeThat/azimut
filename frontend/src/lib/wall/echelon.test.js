import { describe, expect, it } from 'vitest';
import fixture from './echelon.fixture.json';
import WORDS from './echelonWords.json';
import { ECHELONS, echelonLabel, fold, rankOf, readArm, readEchelon } from './echelon.js';

describe('the shared reading of a size', () => {
  it('ranks the sizes smallest first', () => {
    expect(Object.fromEntries(ECHELONS.map(({ key, rank }) => [key, rank]))).toEqual(fixture.rank);
  });

  it.each(fixture.echelon)('reads %s as %s', (text, key) => expect(readEchelon(text)).toBe(key));
  it.each(fixture.arm)('reads the arm of %s as %s', (text, key) => expect(readArm(text)).toBe(key));
});

describe('the words themselves', () => {
  it.each([['echelons', WORDS.echelons.words], ['arms', WORDS.arms.words]])('no word of the %s means two things', (_, words) => {
    const meant = new Map();
    for (const [key, list] of Object.entries(words)) {
      for (const word of list) {
        expect(meant.get(fold(word)) ?? key, word).toBe(key);
        meant.set(fold(word), key);
      }
    }
  });
});

describe('what is shown', () => {
  it('names a known size and leaves anything else as typed', () => {
    expect([echelonLabel('Bde'), echelonLabel(' Night shift '), echelonLabel(null)]).toEqual(['Brigade', 'Night shift', '']);
    expect([rankOf('Bde'), rankOf('corps'), rankOf('Night shift'), rankOf(undefined)]).toEqual([5, 7, null, null]);
  });
});
