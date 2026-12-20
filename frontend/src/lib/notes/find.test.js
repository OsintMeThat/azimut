import { describe, expect, it } from 'vitest';
import { findIn, foldEach, step } from './find.js';

describe('find in a note', () => {
  it('folds accents and case one character for one, so places stay where they are', () => {
    expect(foldEach('Hélène Barça')).toBe('helene barca');
    expect(foldEach('ÉCARTÉ')).toHaveLength('ÉCARTÉ'.length);
    expect(foldEach('a😀b')).toHaveLength('a😀b'.length);
  });

  it('finds every place the words stand, accents and case aside', () => {
    const text = 'The Etoile, alias Étoilé. ETOILE again.';
    const found = findIn(text, 'etoile');
    expect(found.map(({ from, to }) => text.slice(from, to))).toEqual(['Etoile', 'Étoilé', 'ETOILE']);
    expect(findIn(text, '  ')).toEqual([]);
    expect(findIn('aaaa', 'aa')).toEqual([{ from: 0, to: 2 }, { from: 2, to: 4 }]);
  });

  it('steps round the ends, forward and back', () => {
    expect(step(3, -1)).toBe(0);
    expect(step(3, -1, true)).toBe(2);
    expect(step(3, 2)).toBe(0);
    expect(step(3, 0, true)).toBe(2);
    expect(step(0, 1)).toBe(-1);
  });
});
