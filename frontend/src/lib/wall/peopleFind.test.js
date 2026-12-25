import { describe, expect, it } from 'vitest';
import { isUnknown } from './peopleFace.js';
import { heldOf, matched, offers, whyNone } from './peopleFind.js';

const one = (id, label, type = 'person', attrs = {}) => ({ id, type, label, attrs });
const ILEN = one('per_1', 'Ilen Vescar');
const RADKO = one('per_2', 'Radko Vescar');
const FREIGHT = one('org_1', 'Halven Freight', 'organization');
const TAKES = ['person', 'organization', 'account', 'phone', 'vehicle', 'place'];

describe('what a typed name offers', () => {
  it('puts what is on the wall first, then the case, then a new card', () => {
    const rows = offers({ query: 'vescar', here: [ILEN], found: [ILEN, RADKO], takes: TAKES, notes: true });
    expect(rows.map((row) => row.key)).toEqual(['here per_1', 'case per_2', 'new', 'note']);
  });

  it('leads with a name known whole, wherever it stands', () => {
    const rows = offers({ query: 'radko vescar', here: [one('per_3', 'Radko Vescar the younger')], found: [RADKO], takes: TAKES });
    expect(rows[0]).toMatchObject({ kind: 'case', entity: RADKO });
  });

  it('offers a new card of what the name looks like', () => {
    expect(offers({ query: 'Halven Freight', takes: TAKES })[0]).toMatchObject({ kind: 'new', type: 'organization', label: 'Halven Freight' });
    expect(offers({ query: '@halst_41', takes: TAKES })[0]).toMatchObject({ type: 'account' });
    expect(offers({ query: '-38.3021, 71.6117', takes: TAKES })[0]).toMatchObject({ type: 'place', attrs: { lat: -38.3021, lon: 71.6117 } });
    // a reading that holds only units makes a unit of any name
    expect(offers({ query: 'Ilse Corvane', takes: ['organization'] })[0]).toMatchObject({ type: 'organization', others: [] });
  });

  it('takes a question for a note', () => {
    expect(offers({ query: 'Who paid for the trucks?', takes: TAKES, notes: true }).map((row) => row.kind)).toEqual(['note', 'new']);
  });

  it('offers a pasted list as so many cards', () => {
    expect(offers({ query: 'Ilse Corvane\nHedda Corvane\nEdric Corvane', takes: TAKES })).toEqual([
      { key: 'many', kind: 'many', lines: ['Ilse Corvane', 'Hedda Corvane', 'Edric Corvane'].map((label) => ({ label, type: 'person', attrs: {}, under: null })) },
    ]);
    // each is what its words look like, and what is indented stays under what is above it
    const [row] = offers({ query: 'Quill Holdings\n  Peter Vance\nQM 4471\n+00 555 0173\n8 Tannery Lane', takes: TAKES });
    expect(row.lines.map(({ type, under }) => [type, under])).toEqual([['organization', null], ['person', 0], ['vehicle', null], ['phone', null], ['place', null]]);
    // a reading of forces alone takes them all as forces
    expect(offers({ query: 'Peter Vance\nQM 4471', takes: ['organization'] })[0].lines.map(({ type }) => type)).toEqual(['organization', 'organization']);
  });

  it('makes nobody of several lines that are no list, and says why', () => {
    const letter = 'Dear Ilse,\nThe trucks left before the bridge was closed, and nobody saw them come back.';
    expect(offers({ query: letter, takes: TAKES })).toEqual([]);
    expect(offers({ query: letter, takes: TAKES, notes: true })).toEqual([{ key: 'note', kind: 'note', text: letter }]);
    expect(whyNone(letter)).toContain('reads as a sentence, not as a name.');
    const names = Array.from({ length: 212 }, (_, i) => `${i + 1}th Company`).join('\n');
    expect(offers({ query: names, takes: TAKES })).toEqual([]);
    expect(whyNone(names)).toBe('A list has 200 names at most, this one has 212. Paste it in parts.');
    expect([whyNone('Ilse Corvane'), whyNone('Ilse Corvane\nHedda Corvane')]).toEqual(['', '']);
  });

  it('offers no note longer than a wall keeps', () => {
    const long = 'word '.repeat(500);
    expect(offers({ query: long, takes: TAKES, notes: true }).map((row) => row.kind)).toEqual(['new']);
    expect(whyNone(long, { notes: true })).toBe('A note has 2,000 characters at most, this one would have 2,499.');
  });

  it('shows what the case holds before anything is typed', () => {
    expect(offers({ query: ' ', here: [ILEN], found: [ILEN, FREIGHT], takes: TAKES }).map((row) => row.key)).toEqual(['case org_1', 'unknown']);
  });

  it('puts somebody nobody named yet on the wall, each told apart', () => {
    expect(offers({ query: '?', takes: TAKES })).toMatchObject([{ kind: 'new', unknown: true, type: 'person', label: 'Unknown person' }]);
    const first = one('per_9', 'Unknown person');
    expect(offers({ query: 'unkn', here: [first], takes: TAKES }).map((row) => row.key)).toEqual(['here per_9', 'unknown']);
    expect(offers({ query: 'someb', here: [first], takes: TAKES }).at(-1).label).toBe('Unknown person 2');
    expect(offers({ query: 'Somers', takes: TAKES }).map((row) => row.kind)).toEqual(['new']);
    expect(offers({ query: '', takes: ['organization'] })).toEqual([]);
    expect([isUnknown(first), isUnknown(ILEN), isUnknown(one('x', 'Unidentified officer'))]).toEqual([true, false, true]);
  });

  it('reads a name without its accents, by any of its words', () => {
    expect(matched(one('x', 'Édric Corvane'), 'edric')).toBe(1);
    expect(matched(one('x', 'Édric Corvane'), 'corv')).toBe(2);
    expect(matched(one('x', 'Édric Corvane'), 'ilse')).toBe(null);
  });
});

describe('a list the case holds some of', () => {
  it('finds each line by its kind and its name, and never picks between two of a name', async () => {
    const asked = [];
    const read = async (caseId, { types }) => {
      asked.push([caseId, types]);
      return [ILEN, { ...RADKO, status: 'suggested' }, FREIGHT, one('per_4', 'Luc Ammery'), one('per_5', 'luc ammery')];
    };
    const lines = [{ type: 'person', label: 'ilen vescar' }, { type: 'person', label: 'Radko Vescar' }, { type: 'person', label: 'Halven Freight' }, { type: 'organization', label: 'Halven Freight' }, { type: 'person', label: 'Luc Ammery' }];
    expect((await heldOf('c1', lines, { read })).map((entity) => entity?.id ?? null)).toEqual(['per_1', null, null, 'org_1', null]);
    expect(asked).toEqual([['c1', ['person', 'organization']]]);
  });
});
