// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { fitBelow, roomBelow } from './menuRoom.js';

/** A box laid out at `top`…`bottom`, clipping or not. */
function laid(node, { top, bottom, overflow = 'visible' }) {
  node.getBoundingClientRect = () => ({ top, bottom, left: 0, right: 300, width: 300, height: bottom - top });
  node.style.overflowY = overflow;
  return node;
}

/** A menu at `top`, `height` tall, inside a map, inside the page. */
function menuIn({ top = 100, height = 500, map = { top: 0, bottom: 2000, overflow: 'visible' } } = {}) {
  const page = laid(document.createElement('div'), { top: 0, bottom: 5000 });
  const box = laid(document.createElement('div'), map);
  const menu = laid(document.createElement('div'), { top, bottom: top + height });
  box.append(menu);
  page.append(box);
  document.body.append(page);
  return menu;
}

afterEach(() => {
  document.body.innerHTML = '';
});

describe('the room a menu has', () => {
  it('runs down to the window’s edge, a margin kept', () => {
    window.happyDOM.setInnerHeight(600);
    expect(roomBelow(menuIn({ top: 164 }))).toBe(600 - 164 - 8);
  });

  it('stops at a box that cuts off what overflows it, when that edge comes first', () => {
    window.happyDOM.setInnerHeight(800);
    expect(roomBelow(menuIn({ top: 175, map: { top: 131, bottom: 700, overflow: 'hidden' } }))).toBe(700 - 175 - 8);
    // a box that lets it overflow does not cut it
    expect(roomBelow(menuIn({ top: 175, map: { top: 131, bottom: 700, overflow: 'visible' } }))).toBe(800 - 175 - 8);
  });

  it('keeps a few rows in a tiny box', () => {
    window.happyDOM.setInnerHeight(800);
    expect(roomBelow(menuIn({ top: 175, map: { top: 131, bottom: 200, overflow: 'hidden' } }))).toBe(120);
  });

  it('says nothing for a page with no layout, so the stylesheet’s ceiling stays', () => {
    const menu = document.createElement('div');
    document.body.append(menu);
    expect(roomBelow(menu)).toBeNull();
    fitBelow(menu);
    expect(menu.style.maxHeight).toBe('');
  });
});

describe('the menu fitted', () => {
  it('takes the room it has, under its own ceiling, and measures again as the window changes size', () => {
    window.happyDOM.setInnerHeight(600);
    const menu = menuIn({ top: 164 });
    const fitted = fitBelow(menu);
    expect(menu.style.maxHeight).toBe('428px');
    window.happyDOM.setInnerHeight(2000);
    window.dispatchEvent(new Event('resize'));
    expect(menu.style.maxHeight).toBe('640px');
    fitted.destroy();
    window.happyDOM.setInnerHeight(600);
    window.dispatchEvent(new Event('resize'));
    expect(menu.style.maxHeight).toBe('640px');
  });
});
