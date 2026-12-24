// @vitest-environment happy-dom
/**
 * A far day without walking there a month at a time: typed, or reached by its year.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import MonthGrid from './MonthGrid.svelte';

let app;
let root;

function open(props = {}) {
  root = document.createElement('div');
  document.body.append(root);
  app = mount(MonthGrid, { target: root, props });
  flushSync();
}

const line = () => root.querySelector('input');
const heading = () => root.querySelector('.month');
const cell = (iso) => [...root.querySelectorAll('.cell')].find((one) => one.title === iso);
const day = (iso) => [...root.querySelectorAll('.day')].find((one) => one.title === iso);
const named = (name) => root.querySelector(`[aria-label="${name}"]`);

function press(element) {
  element.click();
  flushSync();
}

function type(text) {
  line().value = text;
  line().dispatchEvent(new Event('input', { bubbles: true }));
  flushSync();
}

function enter() {
  line().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  flushSync();
}

afterEach(() => {
  unmount(app);
  document.body.innerHTML = '';
});

describe('a day typed', () => {
  it('is shown on its month as it is typed, and taken on Enter', () => {
    const onpick = vi.fn();
    open({ value: '2026-12-24', onpick });
    type('3/3/2022');
    expect(heading().textContent).toBe('Mar 2022');
    expect(day('2022-03-03').classList.contains('on')).toBe(true);
    expect(onpick).not.toHaveBeenCalled();
    enter();
    expect(onpick.mock.calls).toEqual([['2022-03-03']]);
  });

  it('is refused outside the bounds, with the reason', () => {
    const onpick = vi.fn();
    open({ value: '2026-12-10', max: '2026-12-24', onpick });
    type('25/12/2026');
    expect(heading().textContent).toBe('Dec 2026');
    enter();
    expect(root.querySelector('.refused').textContent).toBe('The last day here is 24/12/2026.');
    expect(onpick).not.toHaveBeenCalled();
  });
});

describe('the heading', () => {
  it('goes to another year and month in four presses', () => {
    open({ value: '2026-12-24' });
    press(heading());
    expect(cell('2026-12').classList.contains('on')).toBe(true);
    press(root.querySelector('button.title'));
    press(cell('2022'));
    press(cell('2022-03'));
    expect(heading().textContent).toBe('Mar 2022');
    expect(day('2022-03-03')).toBeTruthy();
  });

  it('refuses the months and years every day of which is refused', () => {
    open({ value: '2026-09-12', min: '2025-11-20', max: '2026-09-20' });
    press(heading());
    expect(cell('2026-09').disabled).toBe(false);
    expect(cell('2026-10').disabled).toBe(true);
    expect(named('Next year').disabled).toBe(true);
    press(named('Previous year'));
    expect(cell('2025-10').disabled).toBe(true);
    expect(cell('2025-11').disabled).toBe(false);
    expect(named('Previous year').disabled).toBe(true);
    press(root.querySelector('button.title'));
    expect(cell('2024').disabled).toBe(true);
    expect(cell('2026').disabled).toBe(false);
    expect(named('Earlier years').disabled).toBe(true);
  });
});
