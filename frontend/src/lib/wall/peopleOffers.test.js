import { beforeAll, describe, expect, it, vi } from 'vitest';

vi.mock('../api.js', async () => {
  const { RELATIONS, STATEMENTS } = await import('./people.fixture.js');
  return { api: { get: vi.fn(async (path) => (path.includes('relation-types') ? RELATIONS : path.includes('statement-types') ? STATEMENTS : path.includes('entity-types') ? [{ type: 'person', label: 'Person', mergeable: true }] : [])) } };
});
const { loadRelationTypes } = await import('../relations.svelte.js');
const { loadEntityTypes } = await import('../entityTypes.svelte.js');
const { MAYBE_SAME, tieOffers } = await import('./peopleOffers.js');

const RADKO = { id: 'per_1', type: 'person', label: 'Radko Vescar' };
const BRIGADE = { id: 'org_1', type: 'organization', label: '41st Brigade' };
beforeAll(() => Promise.all([loadRelationTypes(), loadEntityTypes()]));

describe('the menu of a new tie', () => {
  it('offers what the case can say of the two, in words', () => {
    const { rows, own } = tieOffers({ from: RADKO, to: BRIGADE });
    expect(rows.map((row) => row.type).slice(0, 2)).toEqual(['member-of', 'leads']);
    expect(rows.every((row) => !/-/.test(row.words))).toBe(true);
    expect(own).toBe(null);
  });

  it('puts first the reading that typed words mean', () => {
    const { rows, own } = tieOffers({ from: RADKO, to: BRIGADE, text: 'works for' });
    // and keeps them beside the case's own verb
    expect(rows[0]).toMatchObject({ type: 'member-of', direction: 'out', words: 'is a member of', nature: 'works for', typed: 'works for' });
    expect(own).toBe(null);
    expect(tieOffers({ from: RADKO, to: BRIGADE, text: 'member' }).rows[0]).toMatchObject({ type: 'member-of', nature: null });
  });

  it('keeps other words as they are', () => {
    expect(tieOffers({ from: RADKO, to: { ...RADKO, id: 'per_2' }, text: 'owes money to' })).toMatchObject({ rows: [], own: { kind: 'case', nature: 'owes money to' } });
  });

  it('says which is already drawn', () => {
    const tie = { id: 'lnk_1', type: 'member-of', from: 'per_1', to: 'org_1' };
    const { rows } = tieOffers({ from: BRIGADE, to: RADKO, ties: [tie] });
    expect(rows.find((row) => row.type === 'member-of').held).toBe(tie);
  });

  it('offers to make two people one, or to say they may be, once asked to', () => {
    const LUC = { ...RADKO, id: 'per_2', label: 'Luc Ammery' };
    const { rows } = tieOffers({ from: RADKO, to: LUC, same: true });
    expect(rows.slice(-2).map((row) => row.words)).toEqual(['is the same person', 'may be the same person']);
    expect(rows.at(-1)).toMatchObject({ type: 'associated-with', nature: MAYBE_SAME, confidence: 1 });
    expect(tieOffers({ from: RADKO, to: LUC }).rows.some((row) => row.kind === 'merge')).toBe(false);
    expect(tieOffers({ from: RADKO, to: BRIGADE, same: true }).rows.some((row) => row.kind === 'merge')).toBe(false);
  });

  it('weighs a theory with lines of the wall', () => {
    expect(tieOffers({ from: RADKO, to: null, loose: true }).rows.map((row) => row.side)).toEqual([1, -1, 0]);
    expect(tieOffers({ from: RADKO, to: null, loose: true, text: 'paid by' }).own).toEqual({ kind: 'wall', words: 'paid by', side: 0 });
  });
});
