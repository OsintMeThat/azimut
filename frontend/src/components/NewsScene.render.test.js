// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import NewsScene from './NewsScene.svelte';
import WHATS_NEW from '../lib/whatsNew.json';
import { LEAVE_MS, SCENES } from '../lib/newsScene.svelte.js';

let live = null;

beforeEach(() => {
  vi.useFakeTimers();
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});
afterEach(() => {
  if (live) unmount(live);
  live = null;
  vi.useRealTimers();
  document.body.innerHTML = '';
});

function show(page, props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(NewsScene, { target, props: { page, ...props } });
  flushSync();
}
const wait = (ms) => {
  vi.advanceTimersByTime(ms);
  flushSync();
};
const has = (selector) => document.querySelector(selector) !== null;

describe('a drawn page', () => {
  it('draws every scene there is, still, for a reader who asked for less motion', () => {
    for (const scene of Object.keys(SCENES)) {
      show({ scene, cards: [] }, { calm: true });
      expect(document.querySelector('.canvas').children.length, scene).toBe(1);
      const before = document.body.innerHTML;
      wait(60_000);
      expect(document.body.innerHTML, `${scene} moved`).toBe(before);
      unmount(live);
      live = null;
      document.body.innerHTML = '';
    }
  });

  it('plays Scout’s answer to its end, then starts over', () => {
    show({ scene: 'scout' });
    expect(has('.chat.on')).toBe(false);
    wait(1600);
    expect(has('.chat.on')).toBe(true);
    // the question is typed letter by letter before it is asked
    wait(700);
    wait(26 * 5);
    expect(document.querySelector('.ask').textContent.trim()).toMatch(/^Is th/);
    expect(has('.asked.on')).toBe(false);
    wait(9_500);
    expect(has('.said.on')).toBe(true);
    expect(has('.kept.on')).toBe(true);
    expect(document.querySelectorAll('.step.done')).toHaveLength(3);
    wait(5_200 + LEAVE_MS);
    expect(has('.chat.on')).toBe(false);
  });

  it('ends still on what the page tells: Scout’s answer, the plan chosen, the crop signed', () => {
    show({ scene: 'scout' }, { calm: true });
    expect(has('.said.on') && has('.kept.on')).toBe(true);
    unmount(live);
    show({ scene: 'add-scout' }, { calm: true });
    expect(document.querySelectorAll('.plan.on')).toHaveLength(1);
    expect(has('.hello.on')).toBe(true);
    unmount(live);
    show({ scene: 'signed' }, { calm: true });
    expect(has('.caption.on') && has('.marks.on')).toBe(true);
  });

  it('is a picture to a screen reader, but for the last page, whose words are in it', () => {
    show({ scene: 'sketch' });
    expect(document.querySelector('.scene').getAttribute('aria-hidden')).toBe('true');
    unmount(live);
    const last = WHATS_NEW['0.3.5'].pages.at(-1);
    show(last);
    expect(document.querySelector('.scene').hasAttribute('aria-hidden')).toBe(false);
    for (const card of last.cards) expect(document.querySelector('.also').textContent).toContain(card.title);
    const tip = document.querySelector('.kofi a');
    expect([tip.target, tip.rel]).toEqual(['_blank', 'noreferrer']);
  });
});
