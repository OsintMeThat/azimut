import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../api.js', async () => {
  const { RELATIONS, STATEMENTS } = await import('./people.fixture.js');
  return { api: { get: vi.fn(async (path) => (path.includes('relation-types') ? RELATIONS : path.includes('statement-types') ? STATEMENTS : path.includes('entity-types') ? [{ type: 'person', label: 'Person', mergeable: true }] : [])) } };
});
const { loadRelationTypes } = await import('../relations.svelte.js');
const { readFacts } = await import('./day.js');
const { dayNeeded, filed, readings, readWords } = await import('./peopleWords.js');

const ilse = { id: 'ilse', type: 'person', label: 'Ilse Corvane' };
const luc = { id: 'luc', type: 'person', label: 'Luc Ammery' };
const archive = { id: 'archive', type: 'organization', label: 'Quillmere Archive' };
const car = { id: 'car', type: 'vehicle', label: 'QM 4471' };
const flat = { id: 'flat', type: 'place', label: '4 Mill Lane' };
const market = { id: 'photo', type: 'media', label: 'Hollin Market' };

beforeEach(() => loadRelationTypes());

describe('the words offered between two cards', () => {
  it('come from what the case allows, the likeliest first, never a slug', () => {
    expect(readings(ilse, archive).map((row) => row.words)).toEqual(['is a member of', 'leads', 'owns', 'is tied to']);
    expect(readings(ilse, luc).map((row) => row.words)).toEqual(['is a parent of', 'is a child of', 'is the partner of', 'brother or sister of', 'works with', 'friend of', 'is tied to']);
    expect(readings(car, ilse).map((row) => row.words)).toEqual(['is used by', 'is owned by']);
    expect(readings(ilse, market)).toEqual([]);
  });

  it('reads typed words as the verb they mean', () => {
    const said = (text, a, b) => {
      const { kind, type, direction, nature } = readWords(text, a, b);
      return [kind, type, direction, nature];
    };
    // the case's verb, with the words it was typed in: they read true from the first card alone
    expect(said('works at', ilse, archive)).toEqual(['case', 'member-of', 'out', 'works at']);
    expect(said('Director of', ilse, archive)).toEqual(['case', 'leads', 'out', 'director of']);
    expect(said('member of', ilse, archive)).toEqual(['case', 'member-of', 'out', null]);
    expect(said('employs', archive, ilse)).toEqual(['case', 'member-of', 'in', null]);
    expect(said('Is a member of', ilse, archive)).toEqual(['case', 'member-of', 'out', null]);
    expect(said('married to', ilse, luc)).toEqual(['case', 'partner-of', 'out', 'married']);
    expect(said('is his son', luc, ilse)).toEqual(['case', 'parent-of', 'in', null]);
    expect(said('drives', ilse, car)).toEqual(['case', 'uses', 'out', 'drives']);
    expect(said('is led by', archive, ilse)).toEqual(['case', 'leads', 'in', null]);
  });

  it('keeps other words as the tie’s own between people and groups, and on the wall elsewhere', () => {
    expect(readWords('former sister-in-law of', ilse, luc)).toMatchObject({ kind: 'case', type: 'associated-with', nature: 'former sister-in-law of' });
    expect(readWords('was sold to', car, ilse)).toMatchObject({ kind: 'wall', words: 'was sold to' });
    expect(readWords('  ', ilse, luc)).toBe(null);
  });
});

describe('a place', () => {
  it('is where somebody lives, works or was seen, and where a unit is based', () => {
    expect(readings(ilse, flat).map((row) => row.words)).toEqual(['lives there', 'works there', 'seen there']);
    expect(readings(archive, flat).map((row) => row.words)).toEqual(['based there', 'has a site there', 'seen there']);
    expect(readings(car, flat).map((row) => row.words)).toEqual(['seen there']);
  });

  it('takes typed words the same way, and never keeps a sighting as a line of the wall', () => {
    const said = (text, who = ilse) => { const { kind, type, nature } = readWords(text, who, flat); return [kind, type, nature]; };
    expect(said('works at')).toEqual(['case', 'based-at', 'work']);
    expect(said('lives in')).toEqual(['case', 'based-at', 'home']);
    expect(said('was seen at')).toEqual(['case', 'seen-at', null]);
    expect(said('spotted near', car)).toEqual(['case', 'seen-at', null]);
    expect(said('headquartered in', archive)).toEqual(['case', 'based-at', null]);
  });

  it('files each as what it is, a sighting on its day alone', () => {
    const [home, , seen] = readings(ilse, flat);
    expect(filed(home, ilse, flat)).toEqual({ link: { type: 'based-at', from: 'ilse', to: 'flat', nature: 'home' } });
    expect(filed(home, ilse, flat, '2020').statement).toMatchObject({ states: 'based-at', about: 'ilse', at: 'flat', value: 'home' });
    expect(filed(seen, ilse, flat, '2025-11-14T19:40:00').statement).toMatchObject({ states: 'seen-at', about: 'ilse', at: 'flat', when: '2025-11-14T19:40:00' });
  });

  it('asks its day of a sighting, and of what a dated one would hide', () => {
    const stated = (states, target, more) => ({ id: 's1', states, about: 'ilse', joins: null, at: target, when: { start: '2020-01-01', end: null }, contradicts: [], cites: [], status: 'confirmed', ...more });
    const facts = (...statements) => readFacts({ entities: {}, links: [], statements });
    const [home, work, seen] = readings(ilse, flat);
    expect(dayNeeded(seen, ilse, flat, facts())).toBe('seen');
    expect(dayNeeded(home, ilse, flat, facts())).toBe('');
    const dated = facts(stated('based-at', 'elsewhere', { value: 'home' }));
    expect(dayNeeded(home, ilse, flat, dated)).toBe('dated');
    // somebody works in several places
    expect(dayNeeded(work, ilse, flat, dated)).toBe('');
    expect(dayNeeded(work, ilse, flat, facts(stated('based-at', 'flat', { value: 'work' })))).toBe('dated');
  });
});

describe('what a reading files', () => {
  it('is a tie with no date, turned the way its verb reads', () => {
    expect(filed({ type: 'leads', direction: 'in', nature: null }, archive, ilse)).toEqual({ link: { type: 'leads', from: 'ilse', to: 'archive' } });
  });
  it('is a dated statement once a day is given', () => {
    expect(filed({ type: 'leads', direction: 'out', nature: null }, ilse, archive, '2026-03-02').statement).toMatchObject({ states: 'led-by', about: 'archive', joins: 'ilse', when: '2026-03-02' });
    expect(filed({ type: 'associated-with', direction: 'out', nature: 'works with' }, ilse, luc, '2026').statement).toMatchObject({ value: 'works with', when: '2026' });
    expect(filed({ type: 'associated-with', direction: 'out', nature: 'maybe the same as', confidence: 1 }, ilse, luc, '2026').statement.confidence).toBe('possible');
  });
});
