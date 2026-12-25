import { describe, expect, it } from 'vitest';
import { isUnknown } from './peopleFace.js';
import { heldOf, matched, offers } from './peopleFind.js';

const one = (id, label, type = 'person', attrs = {}) => ({ id, type, label, attrs });
const ILEN = one('per_1', 'Ilen Vescar');
const RADKO = one('per_2', 'Radko Vescar');
const FREIGHT = one('org_1', 'Halven Freight', 'organization');
const TAKES = ['person', 'organization', 'account', 'phone', 'vehicle', 'place'];

describe('what a typed name offers', () => {
  it('puts what is on the wall first, then the case, then a new card', () => {
    const rows = offers({ query: 'vescar', here: [ILEN], found: [ILEN, RADKO], takes: TAKES });
    expect(rows.map((row) => row.key)).toEqual(['here per_1', 'case per_2', 'new']);
  });

  it('leads with a name known whole, wherever it stands', () => {
    const rows = offers({ query: 'radko vescar', here: [one('per_3', 'Radko Vescar the younger')], found: [RADKO], takes: TAKES });
    expect(rows[0]).toMatchObject({ kind: 'case', entity: RADKO });
  });

  it('hands a name nobody has to the box that creates, which asks what it is', () => {
    expect(offers({ query: ' Halven Freight ', takes: TAKES })).toEqual([{ key: 'new', kind: 'new', label: 'Halven Freight' }]);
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

  it('makes nobody of several lines that are no list', () => {
    const letter = 'Dear Ilse,\nThe trucks left before the bridge was closed, and nobody saw them come back.';
    expect(offers({ query: letter, takes: TAKES })).toEqual([]);
    const names = Array.from({ length: 212 }, (_, i) => `${i + 1}th Company`).join('\n');
    expect(offers({ query: names, takes: TAKES })).toEqual([]);
  });

  it('shows what the case holds before anything is typed', () => {
    expect(offers({ query: ' ', here: [ILEN], found: [ILEN, FREIGHT], takes: TAKES }).map((row) => row.key)).toEqual(['case org_1']);
  });

  it('names somebody nobody named yet, each told apart', () => {
    expect(offers({ query: '?', takes: TAKES })).toEqual([{ key: 'new', kind: 'new', label: 'Unknown person' }]);
    const first = one('per_9', 'Unknown person');
    expect(offers({ query: 'unkn', here: [first], takes: TAKES }).map((row) => row.key)).toEqual(['here per_9', 'new']);
    expect(offers({ query: 'someb', here: [first], takes: TAKES }).at(-1).label).toBe('Unknown person 2');
    expect(offers({ query: 'Somers', takes: TAKES }).map((row) => row.label)).toEqual(['Somers']);
    // a reading of forces alone has nobody of that name to make
    expect(offers({ query: 'unknown', takes: ['organization'] }).map((row) => row.label)).toEqual(['unknown']);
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
