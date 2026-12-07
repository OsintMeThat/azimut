import { describe, expect, it } from 'vitest';
import { LITTLE, NOWHERE, WIDE_SLACK, coachHint, isStraight, placesText, rarityOf, shareText, sharperHint, toneOf, worthRows } from './coach.js';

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

  it('says first a clue found nowhere, then a lens not picked, then the clue that tells least', () => {
    const nowhere = coachHint(worth({ c1: 0.96, c2: 0, c3: 0.3 }), CLUES);
    expect(nowhere).toEqual({ id: 'c2', says: 'The tower is found in no place here.', text: 'If the map may lack it, tick May be missing from the map.' });
    const maybe = coachHint(worth({ c2: 0 }), [CLUES[0], { ...CLUES[1], mapped: 'maybe' }]);
    expect(maybe.text).toBe('Check its kind and where it is drawn.');

    const loose = [CLUES[0], { ...CLUES[1], slack: 12.4 }, CLUES[2]];
    expect(coachHint(worth({ c1: 0.96, c2: 0.05, c3: 0.3 }), loose)).toEqual({ id: null, says: '', text: 'No lens: ±12° on each point. Most phones: ×1.' });
    // the camera row's own figure, when it is given: the two never say two numbers
    expect(coachHint(worth({ c1: 0.96, c2: 0.05, c3: 0.3 }), loose, { lensCost: 15 }).text).toBe('No lens: ±15° on each point. Most phones: ×1.');
    expect(WIDE_SLACK).toBeLessThan(12);

    const little = coachHint(worth({ c1: 0.84, c2: 0.05, c3: 0.97 }), CLUES);
    expect(little).toEqual({ id: 'c3', says: 'The buildings are found in 97% of the places here.', text: 'One building standing out says more than the block.' });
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
