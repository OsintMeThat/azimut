// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import Coach from './Coach.svelte';

/** The coach: the one hint that would tell more, under the clue list that shows what each tells. */

const CLUES = [
  { id: 'c1', kind: 'road', how: 'photo', shape: { kind: 'line', points: [[0, 20], [0, 400]] } },
  { id: 'c2', kind: 'tower', how: 'click', bearing: 12, slack: 2, band: 'mid' },
  { id: 'c3', kind: 'worship', how: 'plan', shape: { kind: 'point', points: [[40, 600]] } },
];
const RESULT = {
  of: 3,
  worth: [
    { id: 'c1', share: 0.96, says: 'The road is found in 96% of the views: draw its bend or a junction to say more.' },
    { id: 'c2', share: 0.12, says: 'The tower is found in 12% of the views.' },
    { id: 'c3', share: 0.03, says: 'The place of worship is found in 3% of the views.' },
  ],
};

let live = null;

function show(props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(Coach, { target, props: { result: RESULT, clues: CLUES, ...props } });
  flushSync();
}

afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the coach', () => {
  it('gives one hint, for the clue that tells least, under the key to the gauges', () => {
    show();
    expect(document.querySelector('.lc-key').textContent).toBe('Rare clues narrow it most.');
    const hints = document.querySelectorAll('.lc-hint');
    expect(hints).toHaveLength(1);
    expect(hints[0].textContent.replace(/\s+/g, ' ').trim()).toBe('The road is found in 96% of the places here. A tag says more than its kind: try More precise, or a pair held nearer.');
    expect(document.body.textContent).not.toMatch(/probab|likel|chance/i);
  });

  it('gives no hint when every clue tells', () => {
    show({ result: { ...RESULT, worth: RESULT.worth.map((one) => ({ ...one, share: 0.2 })) } });
    expect(document.querySelector('.lc-hint')).toBeNull();
  });

  it('says a clue found nowhere first, and the box that lets the map lack it', () => {
    show({ result: { ...RESULT, worth: [RESULT.worth[0], { id: 'c2', share: 0, says: '' }, RESULT.worth[2]] } });
    expect(document.querySelector('.lc-hint').textContent).toContain('If the map may lack it, tick May be missing from the map.');
  });

  it('holds its hint while the clues have changed since the score, and says nothing before a result', () => {
    show({ stale: true });
    expect(document.querySelector('.lc-hint')).toBeNull();
    expect(document.querySelector('.lc-key')).toBeNull();
    unmount(live);
    document.body.innerHTML = '';
    show({ result: null });
    expect(document.body.textContent.trim()).toBe('');
  });

  it('leaves its hint to Results while the top tier is too wide, and never nags for a lens', () => {
    show({ hint: false });
    expect(document.querySelector('.lc-hint')).toBeNull();
    unmount(live);
    document.body.innerHTML = '';
    // a loose click with every clue telling: the search tries lenses, nothing to say
    show({ clues: [CLUES[0], { ...CLUES[1], slack: 12 }, CLUES[2]], result: { ...RESULT, worth: RESULT.worth.map((one) => ({ ...one, share: 0.2 })) } });
    expect(document.querySelector('.lc-hint')).toBeNull();
  });
});

