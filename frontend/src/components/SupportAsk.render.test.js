// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import SupportAsk from './SupportAsk.svelte';
import { ARM_MS, STAY_MS } from '../lib/supportAsk.js';

let live = null;

function show(props = {}) {
  const onsupport = vi.fn((event) => event.preventDefault());
  const onlater = vi.fn();
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(SupportAsk, { target, intro: false, props: { kofi: 'https://ko-fi.invalid/test', onsupport, onlater, ...props } });
  flushSync();
  return { onsupport, onlater };
}

const card = () => document.querySelector('.support-ask');
const press = (key) => window.dispatchEvent(new KeyboardEvent('keydown', { key }));

afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the tip card', () => {
  it('asks in one line, with Support and Later', () => {
    show();
    expect(card().querySelector('strong').textContent).toBe('Has Azimut helped you?');
    expect(card().querySelector('.ask-line').textContent).toBe("It's made by one analyst, in their spare time.");
    expect([...card().querySelectorAll('a, button')].map((node) => node.textContent.trim())).toEqual(['Support', 'Later']);
  });

  it('opens Ko-fi in its own tab, telling it nothing of the app', () => {
    const { onsupport } = show();
    const support = card().querySelector('a');
    expect(support.getAttribute('href')).toBe('https://ko-fi.invalid/test');
    expect(support.getAttribute('target')).toBe('_blank');
    expect(support.getAttribute('rel')).toBe('noreferrer');
    support.click();
    expect(onsupport).toHaveBeenCalledOnce();
  });

  it('takes no focus: the work goes on beside it', () => {
    const field = document.createElement('input');
    document.body.append(field);
    field.focus();
    show();
    expect(document.activeElement).toBe(field);
    expect(card().getAttribute('aria-modal')).toBe(null);
  });

  it('lets presses through while it comes, so one meant for a button under it lands there', () => {
    vi.useFakeTimers();
    try {
      show();
      expect(card().classList.contains('armed')).toBe(false);
      vi.advanceTimersByTime(ARM_MS);
      flushSync();
      expect(card().classList.contains('armed')).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it('goes home on Later or Escape', () => {
    const { onlater } = show();
    card().querySelector('button').click();
    press('Escape');
    press('Enter');
    expect(onlater).toHaveBeenCalledTimes(2);
  });

  it('goes home by itself when left alone, but not from under the pointer or the keyboard', () => {
    vi.useFakeTimers();
    try {
      const { onlater } = show();
      for (const [on, off] of [['pointerenter', 'pointerleave'], ['focusin', 'focusout']]) {
        card().dispatchEvent(new Event(on, { bubbles: true }));
        flushSync();
        vi.advanceTimersByTime(STAY_MS * 2);
        expect(onlater).not.toHaveBeenCalled();
        card().dispatchEvent(new Event(off, { bubbles: true }));
        flushSync();
      }
      vi.advanceTimersByTime(STAY_MS - 1);
      expect(onlater).not.toHaveBeenCalled();
      vi.advanceTimersByTime(1);
      expect(onlater).toHaveBeenCalledOnce();
    } finally {
      vi.useRealTimers();
    }
  });

  it('leaves Escape to a dialog opened over it', () => {
    const { onlater } = show();
    document.body.insertAdjacentHTML('beforeend', '<div role="dialog" aria-modal="true"></div>');
    press('Escape');
    expect(onlater).not.toHaveBeenCalled();
  });

  it('thanks once Support was pressed, with nothing left to press', () => {
    show({ thanked: true });
    expect(card().querySelector('strong').textContent).toBe('Thank you.');
    expect(card().querySelector('.ask-line').textContent).toBe('Ko-fi is open in a new tab.');
    expect(card().querySelectorAll('a, button')).toHaveLength(0);
  });
});
