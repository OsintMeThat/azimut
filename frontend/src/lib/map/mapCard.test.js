// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';

const made = vi.hoisted(() => []);
vi.mock('maplibre-gl', () => ({
  Popup: class {
    constructor(options) { Object.assign(this, { options, handlers: {} }); made.push(this); }
    setLngLat(at) { this.at = at; return this; }
    setDOMContent(node) { this.node = node; return this; }
    addTo(map) { this.map = map; return this; }
    on(name, run) { this.handlers[name] = run; return this; }
    getElement() { return { getBoundingClientRect: () => this.box }; }
    remove() { this.gone = true; this.handlers.close?.(); return this; }
  },
}));

const { keepInView, openMapCard, roomIn, sideOf } = await import('./mapCard.js');

const map = (y = 100) => ({
  project: () => ({ x: 100, y }),
  panBy: vi.fn(),
  getContainer: () => ({ clientHeight: 600, getBoundingClientRect: () => ({ left: 0, top: 50, right: 800, bottom: 650, width: 800, height: 600 }) }),
});
const popupAt = (left, top, right, bottom) => ({ getElement: () => ({ getBoundingClientRect: () => ({ left, top, right, bottom, width: right - left, height: bottom - top }) }) });
afterEach(() => { made.length = 0; });

describe('a card on the map', () => {
  it('hangs under a point high on the map and over the others, and keeps that side', () => {
    expect(sideOf(map(100), [2, 48])).toBe('top');
    expect(sideOf(map(500), [2, 48])).toBe('bottom');
    openMapCard(map(100), { at: [2, 48], offset: 22, element: document.createElement('div') });
    expect(made[0].options).toMatchObject({ anchor: 'top', offset: 22, closeOnClick: true });
  });

  it('slides the map just far enough to show the card whole, and not at all when it fits', () => {
    const target = map();
    keepInView(target, popupAt(100, 100, 400, 600), true);
    expect(target.panBy).not.toHaveBeenCalled();
    keepInView(target, popupAt(100, 300, 400, 700), true);
    expect(target.panBy).toHaveBeenLastCalledWith([0, 62], { duration: 200 });
    keepInView(target, popupAt(-20, 100, 280, 400), true);
    expect(target.panBy).toHaveBeenLastCalledWith([-32, 0], { duration: 200 });
    // taller than the map: from its top
    keepInView(target, popupAt(100, 200, 400, 1200), true);
    expect(target.panBy).toHaveBeenLastCalledWith([0, 138], { duration: 200 });
  });

  it('keeps clear of what floats over the map, its sides close on a narrow one', () => {
    const wide = (clientWidth) => ({ getContainer: () => ({ clientWidth }) });
    expect(roomIn(wide(900))).toEqual({ top: 64, bottom: 76, left: 58, right: 82 });
    expect(roomIn(wide(430))).toEqual({ top: 64, bottom: 76, left: 12, right: 12 });
  });

  it('tells of a close by the map, never of the one it was asked for, and follows its point', () => {
    const onclose = vi.fn();
    const card = openMapCard(map(), { at: [2, 48], element: document.createElement('div'), onclose });
    card.move([3, 49]);
    expect(made[0].at).toEqual([3, 49]);
    card.remove();
    expect(made[0].gone).toBe(true);
    expect(onclose).not.toHaveBeenCalled();
    openMapCard(map(), { at: [2, 48], element: document.createElement('div'), onclose });
    made[1].handlers.close();
    expect(onclose).toHaveBeenCalledOnce();
  });
});
