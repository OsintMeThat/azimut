import { describe, expect, it } from 'vitest';
import { kinAt, mayTie } from './familyDrop.js';

const cards = [{ id: 'edric', x: 100, y: 100, w: 200, h: 60 }];

describe('where somebody let go of is tied', () => {
  it('is over a card for a parent, at its sides for a partner, lower for a child', () => {
    expect(kinAt(cards, 200, 104)).toMatchObject({ rel: 'parent', of: 'edric' });
    expect(kinAt(cards, 110, 130)).toMatchObject({ rel: 'partner', of: 'edric' });
    expect(kinAt(cards, 295, 130)).toMatchObject({ rel: 'partner', of: 'edric' });
    expect(kinAt(cards, 200, 150)).toMatchObject({ rel: 'child', of: 'edric' });
    expect(kinAt(cards, 600, 600)).toBe(null);
  });
  it('is marked where they will stand', () => {
    expect(kinAt(cards, 200, 104).line.y).toBeLessThan(100);
    expect(kinAt(cards, 200, 150).line.y).toBeGreaterThan(160);
    expect(kinAt(cards, 295, 130).line.x).toBeGreaterThan(300);
    expect(kinAt(cards, 110, 130).line.x).toBeLessThan(100);
  });
});

describe('whom somebody of the tree may be tied to', () => {
  // josse and hedda, their son edric, his daughter ilse
  const kin = {
    parents: new Map([['edric', [{ id: 'josse' }, { id: 'hedda' }]], ['ilse', [{ id: 'edric' }]]]),
    partners: new Map([['josse', new Map([['hedda', {}]])], ['hedda', new Map([['josse', {}]])]]),
    kids: new Map([['josse', new Set(['edric'])], ['hedda', new Set(['edric'])], ['edric', new Set(['ilse'])]]),
  };
  it('is nobody they descend from, nor who is tied to them so already', () => {
    expect(mayTie(kin, 'ilse', { rel: 'parent', of: 'josse' })).toBe(false);
    expect(mayTie(kin, 'josse', { rel: 'child', of: 'ilse' })).toBe(false);
    expect(mayTie(kin, 'ilse', { rel: 'child', of: 'edric' })).toBe(false);
    expect(mayTie(kin, 'hedda', { rel: 'partner', of: 'josse' })).toBe(false);
    expect(mayTie(kin, 'ilse', { rel: 'child', of: 'ilse' })).toBe(false);
  });
  it('is anybody else', () => {
    expect(mayTie(kin, 'oren', { rel: 'partner', of: 'ilse' })).toBe(true);
    expect(mayTie(kin, 'oren', { rel: 'parent', of: 'josse' })).toBe(true);
    expect(mayTie(kin, 'ilse', { rel: 'child', of: 'josse' })).toBe(true);
  });
});
