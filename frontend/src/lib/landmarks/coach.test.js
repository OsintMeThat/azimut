import { describe, expect, it } from 'vitest';
import { LITTLE, NOWHERE, clueSuggestion, coachHint, isStraight, placesText, rarityOf, shareText, sharperHint, toneOf, worthRows } from './coach.js';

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

  it('reads a clue the engine said nothing of as unknown, and a first-kind result’s weak clues', () => {
    const rows = worthRows({ weak: [{ id: 'c1', share: 0.9, says: 'The road lines up in 90% of the views here: it tells little.' }] }, CLUES);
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

describe('a line drawn straight or bent', () => {
  it('is straight with two points, or with none far off the line between its ends', () => {
    expect(isStraight([[0, 0], [0, 100]])).toBe(true);
    expect(isStraight([[0, 0], [2, 50], [0, 100]])).toBe(true);
    expect(isStraight([[0, 0], [30, 50], [0, 100]])).toBe(false);
    // an L
    expect(isStraight([[0, 0], [0, 100], [100, 100]])).toBe(false);
  });
});

describe('the hint that would tell more', () => {
  it('asks for the bend of a straight road, a junction once it bends, a line for a road clicked', () => {
    expect(sharperHint(CLUES[0])).toBe('Draw the bend, if it has one.');
    expect(sharperHint({ ...CLUES[0], shape: { kind: 'line', points: [[0, 0], [0, 100], [80, 160]] } })).toBe('A junction says more than a straight road.');
    expect(sharperHint({ kind: 'rail', how: 'photo', shape: { kind: 'line', points: [[0, 0], [0, 100], [80, 160]] } })).toBe('A junction says more than a straight railway.');
    expect(sharperHint({ kind: 'road', how: 'click', bearing: 3 })).toBe('Draw it as a line: its course says more than a point.');
  });

  it('asks for an outline, a distance, an edge, by kind', () => {
    expect(sharperHint({ kind: 'buildings', how: 'click' })).toBe('Draw its outline: a footprint says more than a block.');
    expect(sharperHint({ kind: 'buildings', how: 'click', shape: CLUES[2].shape })).toBe('Say how far it stands: a distance narrows it.');
    expect(sharperHint(CLUES[2])).toBe('One building standing out says more than the block.');
    expect(sharperHint({ kind: 'trees', how: 'click' })).toBe('Draw where the trees end: an edge says more than a wood.');
    expect(sharperHint({ kind: 'field', how: 'click' })).toBe('Draw the field’s outline: its shape says more.');
    expect(sharperHint({ kind: 'tower', how: 'click' })).toBe('Say how far it stands: a distance narrows it.');
    expect(sharperHint({ kind: 'tower', how: 'click', distance_m: 900 })).toBe('A second tower or minaret fixes the angle between them.');
  });

  it('says first a clue found nowhere, then the clue that tells least, never a lens to pick', () => {
    const nowhere = coachHint(worth({ c1: 0.96, c2: 0, c3: 0.3 }), CLUES);
    expect(nowhere).toEqual({ id: 'c2', says: 'The tower is found in no place here.', text: 'If the map may lack it, tick May be missing from the map.' });
    const maybe = coachHint(worth({ c2: 0 }), [CLUES[0], { ...CLUES[1], mapped: 'maybe' }]);
    expect(maybe.text).toBe('Check its kind and where it is drawn.');

    // a click loose for want of a lens is no hint: the search tries lenses
    const loose = [CLUES[0], { ...CLUES[1], slack: 12.4 }, CLUES[2]];
    expect(coachHint(worth({ c1: 0.4, c2: 0.05, c3: 0.3 }), loose)).toBeNull();

    const little = coachHint(worth({ c1: 0.84, c2: 0.05, c3: 0.97 }), CLUES);
    expect(little).toEqual({ id: 'c3', says: 'The buildings are found in 97% of the places here.', text: 'One building standing out says more than the block.' });
  });

  it('says a road drawn bending tells little because its bends are too loose, the camera first', () => {
    const bent = [{ id: 'c1', kind: 'road', how: 'photo', shape: { kind: 'line', points: [[0, 20], [15, 60], [-10, 120], [12, 200]] } }, CLUES[1]];
    const told = coachHint(worth({ c1: 0.93, c2: 0.1 }), bent, { cameraKnown: false });
    expect(told).toEqual({ id: 'c1', says: 'The road is found in 93% of the places here.', text: "This road's bends are too loose to tell: say the camera, or the lens if you know it." });
    expect(coachHint(worth({ c1: 0.93, c2: 0.1 }), bent).text).toBe("This road's bends are too loose to tell: draw where it meets another.");
    // the engine may say so of a line that is not found almost everywhere
    const said = { worth: [{ id: 'c1', share: 0.4, says: '', shape: 'loose' }, { id: 'c2', share: 0.1, says: '' }] };
    expect(coachHint(said, bent, { cameraKnown: false }).id).toBe('c1');
    // a straight road gets the usual hint
    expect(coachHint(worth({ c1: 0.93, c2: 0.1 }), CLUES).text).toBe('Draw the bend, if it has one.');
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
