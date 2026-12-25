import { describe, expect, it } from 'vitest';
import { toSpec } from './composer.js';
import {
  askedSeen, asksOf, datesOf, heldElsewhere, movingDates, normalizeSeen, seenSaid, seenWords, settleSeen, shownAs, states,
} from './proofSeen.js';

const row = (key, entity, more = {}) => ({ key, entity, of: null, model: null, count: null, condition: '', ...more });
const CARDS = {
  tank: { id: 'tank', type: 'equipment-type', label: 'T-90M' },
  truck: { id: 'truck', type: 'vehicle', label: 'White pickup' },
  bde: { id: 'bde', type: 'organization', label: '41st Brigade' },
  radko: { id: 'radko', type: 'person', label: 'Radko Vescar' },
};

describe('who or what a proof shows', () => {
  it('keeps the proof its own rows, and lists the others apart', () => {
    const back = [row('a', 'tank', { count: 3, mine: true, dated: '2026-03-14' }), row('held-1', 'radko', { mine: false })];
    expect(normalizeSeen(back)).toEqual([row('a', 'tank', { count: 3 })]);
    expect(heldElsewhere(back)).toEqual([row('held-1', 'radko')]);
    expect(normalizeSeen(null)).toEqual([]);
    expect(normalizeSeen([{ key: 'a' }, null, 'x'])).toEqual([]);
  });

  it('travels in the document, which is what Undo and a save read', () => {
    expect(toSpec({ panels: [], shapes: [], pastes: [], seen: [row('a', 'tank')] }).seen).toEqual([row('a', 'tank')]);
    expect('seen' in toSpec({ panels: [], shapes: [], pastes: [], seen: [] })).toBe(false);
  });

  it('sends each row beside what the analyst was shown', () => {
    const was = shownAs([row('a', 'tank', { count: 3 })]);
    expect(askedSeen([row('a', 'tank', { count: 4 }), row('b', 'radko')], was)).toEqual([
      { ...row('a', 'tank', { count: 4 }), was: { entity: 'tank', of: null, model: null, count: 3, condition: '' } },
      row('b', 'radko'),
    ]);
  });

  it('takes the answer of the case, and keeps in hand what was changed since', () => {
    const sent = [row('a', 'tank', { count: 3 }), row('b', 'radko'), row('c', 'truck')];
    const base = shownAs(sent);
    // b was taken off elsewhere, a corrected there; c was changed here while it saved, d added
    const now = [sent[0], sent[1], row('c', 'truck', { condition: 'damaged' }), row('d', 'bde')];
    expect(settleSeen(now, base, [row('a', 'tank', { count: 5 }), row('c', 'truck')])).toEqual([
      row('a', 'tank', { count: 5 }), row('c', 'truck', { condition: 'damaged' }), row('d', 'bde'),
    ]);
    // one dropped here while it saved stays dropped, one filed by another tab comes in
    expect(settleSeen([sent[1]], base, [...sent, row('e', 'bde')])).toEqual([sent[1], row('e', 'bde')]);
  });

  it('counts the statements a new date moves', () => {
    const rows = [row('a', 'tank'), row('b', 'truck'), row('c', 'radko')];
    const dated = datesOf([{ ...rows[0], dated: '2026-03-14' }, { ...rows[1], dated: null }, rows[2]]);
    expect(movingDates(rows, dated, '2026-03-14')).toBe(1); // the undated one takes the date
    expect(movingDates(rows, dated, '2026-03-16')).toBe(2);
    expect(movingDates(rows.slice(1), dated, '')).toBe(0);
  });

  it('asks of a thing what the wall counts, and nothing of a person', () => {
    expect(asksOf('person')).toBe(null);
    expect(asksOf('equipment-type')).toMatchObject({ owners: ['organization'], count: true, model: false });
    expect(asksOf('vehicle')).toMatchObject({ owners: ['organization', 'person'], count: false, model: true });
    expect(states(row('a', 'tank'), 'equipment-type')).toBe(false);
    expect(states(row('a', 'tank', { condition: 'destroyed' }), 'equipment-type')).toBe(true);
  });

  it('reads as the statement does', () => {
    expect(seenWords(row('a', 'tank', { of: 'bde', count: 3, condition: 'destroyed' }), CARDS)).toBe('41st Brigade lost 3 × T-90M');
    expect(seenWords(row('a', 'truck', { of: 'radko', condition: 'damaged' }), CARDS)).toBe('Radko Vescar uses White pickup, damaged');
    expect(seenWords(row('a', 'tank', { count: 2 }), CARDS)).toBe('2 × T-90M');
    expect(seenWords(row('a', 'gone'), CARDS)).toBe('');
  });

  it('says what a save did, and nothing when it did nothing', () => {
    expect(seenSaid({ dated: 0, trashed: 0 })).toEqual([]);
    expect(seenSaid(undefined)).toEqual([]);
    expect(seenSaid({ dated: 2, trashed: 1 }, ['Radko Vescar'])).toEqual([
      'Radko Vescar: taken off this proof somewhere else, so not filed again.',
      '2 statements moved to the proof\'s date.', '1 statement moved to the Trash.',
    ]);
  });
});
