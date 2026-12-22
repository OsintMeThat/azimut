import { describe, expect, it } from 'vitest';
import { shownProof } from './shownProof.js';

const saved = { title: 'Ridge', description: 'A ridge', panels: [{ id: 'p1' }], updated_at: 'then', scene: null };

describe('what a saved proof shows', () => {
  it('is the same whatever order its fields come in, its name, scene and dates aside', () => {
    expect(shownProof({ updated_at: 'now', scene: { video: 'a.mp4' }, panels: [{ id: 'p1' }], description: 'A ridge', title: 'Other' }))
      .toBe(shownProof(saved));
  });

  it('moves with its words and its panels', () => {
    expect(shownProof({ ...saved, description: 'Another' })).not.toBe(shownProof(saved));
    expect(shownProof({ ...saved, panels: [] })).not.toBe(shownProof(saved));
  });

  it('reads nothing off an answer that is no proof', () => {
    expect(shownProof(null)).toBe('');
  });
});
