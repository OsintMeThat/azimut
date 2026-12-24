// @vitest-environment happy-dom
/**
 * The calendar, actually mounted.
 *
 * What it replaced was a browser's own picker, and the failures that made it
 * worth replacing are all in the DOM rather than in the source: a calendar that
 * opens over the panel instead of inside it, a day the bounds should have
 * refused, a month arrow that walks into years the service cannot answer for.
 */
import { describe, expect, it, afterEach, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const { default: DayPicker } = await import('./DayPicker.svelte');

const live = [];

function open(props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live.push(mount(DayPicker, { target, props }));
  flushSync();
  return target;
}

const field = (root) => root.querySelector('input');
const calendar = (root) => root.querySelector('.field-act');
const said = (root) => root.querySelector('.refused')?.textContent ?? '';
const days = (root) => [...root.querySelectorAll('.day')];
const dayNamed = (root, iso) => days(root).find((b) => b.title === iso);

afterEach(() => {
  while (live.length) unmount(live.pop());
  document.body.innerHTML = '';
});

function type(root, text) {
  field(root).value = text;
  field(root).dispatchEvent(new Event('input', { bubbles: true }));
  flushSync();
}

function press(root, key) {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
  field(root).dispatchEvent(event);
  flushSync();
}

function leave(root) {
  field(root).dispatchEvent(new Event('blur'));
  flushSync();
}

describe('the field', () => {
  it('shows the day it holds day-first, with its calendar shut', () => {
    const root = open({ value: '2026-09-12' });
    expect(field(root).value).toBe('12/09/2026');
    expect(calendar(root).getAttribute('aria-expanded')).toBe('false');
  });

  it('says what an empty one means, and how to write a day once it is in it', () => {
    const root = open({ value: '', placeholder: 'That day alone' });
    expect(field(root).placeholder).toBe('That day alone');
    field(root).dispatchEvent(new Event('focus'));
    flushSync();
    expect(field(root).placeholder).toBe('dd/mm/yyyy');
  });

  it.each(['3/9/2022', '03.09.2022', '3 sept 2022', '2022-09-03'])('takes %s typed, handed on once', (text) => {
    const onpick = vi.fn();
    const root = open({ value: '2026-09-12', onpick });
    type(root, text);
    expect(onpick).not.toHaveBeenCalled(); // nothing is saved while it is typed
    press(root, 'Enter');
    leave(root);
    expect(onpick.mock.calls).toEqual([['2022-09-03']]);
  });

  it('takes it when the field is left too', () => {
    const onpick = vi.fn();
    const root = open({ onpick });
    type(root, '03/09/2022');
    leave(root);
    expect(onpick.mock.calls).toEqual([['2022-09-03']]);
  });

  it('says why a day is refused, keeps the text, and saves nothing', () => {
    const onpick = vi.fn();
    const root = open({ min: '2026-09-10', max: '2026-09-20', onpick });
    type(root, '31/02/2026');
    leave(root);
    expect(said(root)).toBe('That date does not exist.');
    expect(field(root).value).toBe('31/02/2026');
    type(root, 'Sep 2026');
    expect(said(root)).toBe('');
    press(root, 'Enter');
    expect(said(root)).toBe('Give one full day, like 24/10/2025.');
    type(root, '09/09/2026');
    press(root, 'Enter');
    expect(said(root)).toBe('The first day here is 10/09/2026.');
    type(root, '21/09/2026');
    press(root, 'Enter');
    expect(said(root)).toBe('The last day here is 20/09/2026.');
    expect(onpick).not.toHaveBeenCalled();
  });

  it('empties only where an empty field means something', () => {
    const onpick = vi.fn();
    const plain = open({ value: '2026-09-12', onpick });
    type(plain, '');
    leave(plain);
    expect(field(plain).value).toBe('12/09/2026');
    expect(onpick).not.toHaveBeenCalled();

    const ranged = open({ value: '2026-09-12', clearable: true, onpick });
    type(ranged, '');
    leave(ranged);
    expect(onpick.mock.calls).toEqual([['']]);
  });

  it('gives the day back on Escape, and leaves the next Escape to the panel', () => {
    const outside = vi.fn();
    window.addEventListener('keydown', outside);
    const root = open({ value: '2026-09-12' });
    type(root, '03/09');
    press(root, 'Escape');
    expect(field(root).value).toBe('12/09/2026');
    expect(outside).not.toHaveBeenCalled();
    press(root, 'Escape');
    expect(outside).toHaveBeenCalledTimes(1);
    window.removeEventListener('keydown', outside);
  });
});

describe('the calendar it opens', () => {
  it('is drawn in the panel, not over it', () => {
    const root = open({ value: '2026-09-12' });
    calendar(root).click();
    flushSync();
    const cal = root.querySelector('.cal');
    expect(cal).not.toBe(null);
    // the whole reason it exists: nothing here is positioned out of the flow,
    // so no edge of any panel can cut it
    expect(getComputedStyle(cal).position).not.toBe('absolute');
    expect(getComputedStyle(cal).position).not.toBe('fixed');
  });

  it('opens on the month of the day it holds, and walks whole months', () => {
    const root = open({ value: '2026-09-12' });
    calendar(root).click();
    flushSync();
    expect(root.querySelector('.month').textContent).toBe('Sep 2026');
    root.querySelector('[aria-label="Previous month"]').click();
    flushSync();
    expect(root.querySelector('.month').textContent).toBe('Aug 2026');
  });

  it('hands the day back in the one form the services take, and closes', () => {
    const onpick = vi.fn();
    const root = open({ value: '2026-09-12', onpick });
    calendar(root).click();
    flushSync();
    dayNamed(root, '2026-09-03').click();
    flushSync();
    expect(onpick).toHaveBeenCalledWith('2026-09-03');
    expect(root.querySelector('.cal')).toBe(null);
  });

  it('has no second line to type in under a field that is one', () => {
    const root = open({ value: '2026-09-12' });
    calendar(root).click();
    flushSync();
    expect(root.querySelectorAll('input')).toHaveLength(1);
  });

  it('marks the day it holds, and refuses the ones outside its bounds', () => {
    const root = open({ value: '2026-09-12', min: '2026-09-10', max: '2026-09-20' });
    calendar(root).click();
    flushSync();
    expect(dayNamed(root, '2026-09-12').classList.contains('on')).toBe(true);
    expect(dayNamed(root, '2026-09-09').disabled).toBe(true);
    expect(dayNamed(root, '2026-09-21').disabled).toBe(true);
    expect(dayNamed(root, '2026-09-15').disabled).toBe(false);
  });

  it('greys the arrow into a month every day of which is refused', () => {
    const root = open({ value: '2026-09-12', min: '2026-09-01', max: '2026-09-30' });
    calendar(root).click();
    flushSync();
    expect(root.querySelector('[aria-label="Next month"]').disabled).toBe(true);
    expect(root.querySelector('[aria-label="Previous month"]').disabled).toBe(true);
  });

  it('takes the day back out only where an empty field means something', () => {
    const onpick = vi.fn();
    const plain = open({ value: '2026-09-12', onpick });
    calendar(plain).click();
    flushSync();
    expect([...plain.querySelectorAll('.act')].map((b) => b.textContent.trim())).toEqual(['Today']);

    const ranged = open({ value: '2026-09-12', clearable: true, onpick });
    calendar(ranged).click();
    flushSync();
    const clear = [...ranged.querySelectorAll('.act')].find((b) => b.textContent.trim() === 'Clear');
    clear.click();
    flushSync();
    expect(onpick).toHaveBeenCalledWith('');
  });
});
