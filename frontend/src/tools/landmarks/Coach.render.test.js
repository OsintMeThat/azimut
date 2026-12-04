// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import Coach from './Coach.svelte';

/** The coach: what each clue tells as it is drawn, and the one hint that would tell more. */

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
const onfocus = vi.fn();

function show(props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(Coach, { target, props: { result: RESULT, clues: CLUES, onfocus, ...props } });
  flushSync();
}

const rows = () => [...document.querySelectorAll('.lc-row')];

afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
  onfocus.mockReset();
});

describe('the coach', () => {
  it('shows a row per clue, numbered, with the share of the views it is found in as a gauge', () => {
    show();
    expect(rows().map((row) => [row.querySelector('.lc-n').textContent, row.querySelector('.lc-name').textContent, row.querySelector('.lc-share').textContent])).toEqual([
      ['1', 'Road', '96%'],
      ['2', 'Tower', '12%'],
      ['3', 'Worship', '3%'],
    ]);
    expect(rows().map((row) => row.querySelector('.lc-gauge i').style.width)).toEqual(['96%', '12%', '3%']);
    // a clue found almost everywhere is told apart, and the engine's words stay on its row
    expect(rows()[0].classList.contains('little')).toBe(true);
    expect(rows()[1].classList.contains('tells')).toBe(true);
    expect(rows()[0].title).toBe(RESULT.worth[0].says);
    expect(document.querySelector('.lc-key').textContent).toBe('The fewer views a clue is found in, the more it tells.');
  });

  it('gives one hint, for the clue that tells least, lit in the list', () => {
    show();
    const hints = document.querySelectorAll('.lc-hint');
    expect(hints).toHaveLength(1);
    expect(hints[0].textContent.replace(/\s+/g, ' ').trim()).toBe('The road is found in 96% of the views here. Draw the bend, if it has one.');
    expect(rows()[0].classList.contains('hinted')).toBe(true);
    expect(document.body.textContent).not.toMatch(/probab|likel|chance/i);
  });

  it('gives no hint when every clue tells', () => {
    show({ result: { ...RESULT, worth: RESULT.worth.map((one) => ({ ...one, share: 0.2 })) } });
    expect(document.querySelector('.lc-hint')).toBeNull();
  });

  it('says a clue found nowhere first', () => {
    show({ result: { ...RESULT, worth: [RESULT.worth[0], { id: 'c2', share: 0, says: '' }, RESULT.worth[2]] } });
    expect(rows()[1].classList.contains('nowhere')).toBe(true);
    expect(rows()[1].querySelector('.lc-share').textContent).toBe('none');
    expect(document.querySelector('.lc-hint').textContent).toContain('If the map may lack it, say it may not be mapped.');
  });

  it('picks a clue from its row, and lights the one picked', () => {
    show({ focus: 'c2' });
    expect(rows()[1].classList.contains('on')).toBe(true);
    expect(rows()[1].getAttribute('aria-pressed')).toBe('true');
    rows()[2].click();
    expect(onfocus).toHaveBeenCalledWith('c3');
  });

  it('fades and holds its hint while the clues have changed since the score', () => {
    show({ stale: true });
    expect(document.querySelector('.lc').classList.contains('stale')).toBe(true);
    expect(document.querySelector('.lc-hint')).toBeNull();
  });

  it('shows a dash for a clue not scored, and nothing at all before a result', () => {
    show({ result: { of: 3, worth: [RESULT.worth[0]] } });
    expect(rows()[1].querySelector('.lc-share').textContent).toBe('–');
    unmount(live);
    document.body.innerHTML = '';
    show({ result: null });
    expect(document.querySelector('.lc')).toBeNull();
  });
});
