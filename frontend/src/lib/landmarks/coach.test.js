import { describe, expect, it } from 'vitest';
import { LITTLE, NOWHERE, clueSuggestion, coachHint, placesText, rarityOf, shareText, toneOf, worthRows } from './coach.js';

const CLUES = [
  { id: 'c1', kind: 'road', how: 'photo', shape: { kind: 'line', points: [[0, 20], [0, 400]] } },
  { id: 'c2', kind: 'tower', how: 'click', bearing: 12, slack: 2, band: 'mid', distance_m: null },
  { id: 'c3', kind: 'buildings', how: 'plan', shape: { kind: 'polygon', points: [[-10, 90], [10, 90], [10, 110], [-10, 110]] } },
];
const worth = (shares) => ({ worth: Object.entries(shares).map(([id, share]) => ({ id, share, says: `Engine on ${id}` })) });

describe('what each clue tells', () => {
  it('reads each clue’s share in the list’s order, numbered, with its tone', () => {
    const rows = worthRows(worth({ c1: 0.96, c2: 0.04, c3: 0 }), CLUES);
    expect(rows.map((row) => [row.n, row.label, row.text, row.tone])).toEqual([
      [1, 'Road', '96%', 'little'],
      [2, 'Tower', '4%', 'tells'],
      [3, 'Buildings', 'none', 'nowhere'],
    ]);
    expect(rows[0].says).toBe('Engine on c1');
  });

  it('reads a clue the engine said nothing of as unknown', () => {
    const rows = worthRows(worth({ c1: 0.9 }), CLUES);
    expect(rows.map((row) => [row.share, row.tone])).toEqual([
      [0.9, 'little'],
      [null, null],
      [null, null],
    ]);
    expect(worthRows(null, CLUES).every((row) => row.share === null)).toBe(true);
  });

  it('writes a share plainly, never a probability', () => {
    expect([0, 0.004, 0.04, 0.5, 1].map(shareText)).toEqual(['none', 'under 1%', '4%', '50%', '100%']);
    expect(shareText(null)).toBe('');
    expect([LITTLE, LITTLE - 0.01, NOWHERE, NOWHERE + 0.001].map(toneOf)).toEqual(['little', 'tells', 'nowhere', 'tells']);
    expect(toneOf(Number.NaN)).toBeNull();
  });
});

describe('the hint that would tell more', () => {
  it('says first a clue found nowhere, then the clue that tells least', () => {
    const nowhere = coachHint(worth({ c1: 0.96, c2: 0, c3: 0.3 }), CLUES);
    expect(nowhere).toEqual({ id: 'c2', says: 'The tower is found in no place here.', text: 'If the map may lack it, tick May be missing from the map.' });
    const maybe = coachHint(worth({ c2: 0 }), [CLUES[0], { ...CLUES[1], mapped: 'maybe' }]);
    expect(maybe.text).toBe('Check its kind and where it is drawn.');

    const little = coachHint(worth({ c1: 0.84, c2: 0.05, c3: 0.97 }), CLUES);
    expect(little).toEqual({ id: 'c3', says: 'The buildings are found in 97% of the places here.', text: 'A tag says more than its kind: try More precise, or a pair held nearer.' });
  });

  it('suggests May be missing for buildings drawn close, and the pole tag for a tower close by', () => {
    const near = { id: 'c1', kind: 'buildings', how: 'photo', mapped: 'auto' };
    expect(clueSuggestion(near, { nearest: 12 })).toMatchObject({ id: 'missing', patch: { mapped: 'maybe' } });
    expect(clueSuggestion(near, { nearest: 40 })).toBeNull();
    expect(clueSuggestion({ ...near, mapped: 'maybe' }, { nearest: 12 })).toBeNull();
    const tower = { id: 'c2', kind: 'tower', how: 'click', band: 'near' };
    expect(clueSuggestion(tower)).toMatchObject({ id: 'pole', patch: { tag: 'power=pole' } });
    expect(clueSuggestion({ ...tower, distance_m: 400 })).toBeNull();
    expect(clueSuggestion({ ...tower, band: 'mid' })).toBeNull();
    expect(clueSuggestion({ ...tower, tag: 'man_made=mast' })).toBeNull();
    // named by a filter or a script, the tag would wipe it: not offered
    expect(clueSuggestion({ ...tower, filter: '[man_made=mast]' })).toBeNull();
    expect(clueSuggestion({ ...tower, query: 'nwr[man_made=mast];out;' })).toBeNull();
    // with no country pack over the area, it says where the tag is read from
    expect(clueSuggestion(tower, { packHere: false }).text).toBe('A pole this close? The tag power=pole finds power poles, read from a country pack: load one under Map data.');
    expect(clueSuggestion(tower, { packHere: true }).text).toBe('A pole this close? The tag power=pole finds power poles.');
    expect(clueSuggestion({ ...tower, off: true })).toBeNull();
  });

  it('says nothing when every clue tells, or of a clue said to be none that way', () => {
    expect(coachHint(worth({ c1: 0.4, c2: 0.05, c3: 0.3 }), CLUES)).toBeNull();
    expect(coachHint(worth({ c1: 0.99 }), [{ ...CLUES[0], seen: false }])).toBeNull();
    expect(coachHint(null, CLUES)).toBeNull();
  });
});

describe('a clue’s rarity', () => {
  it('reads rare or common, the share kept for its hover, never a chance', () => {
    expect(rarityOf(0.11)).toBe('rare');
    expect(rarityOf(0.9)).toBe('common');
    expect(rarityOf(0)).toBe('nowhere');
    expect(rarityOf(null)).toBeNull();
    expect(placesText(0.11)).toBe('Found in 11% of places');
    expect(placesText(0)).toBe('Found in no place here');
  });
});
