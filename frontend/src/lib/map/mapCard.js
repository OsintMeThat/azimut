/**
 * A card over the map that takes some working in: it opens on the side of its point with
 * the most room, keeps that side as it grows, and slides the map to stay whole in it.
 */
import { Popup } from 'maplibre-gl';

/**
 * A card taller than the room around its mark opens off the map's edge, where its
 * buttons cannot be reached: the map slides just far enough to show it whole, and
 * not at all when it fits. A card taller than the map is shown from its top.
 * `margin` is the room kept free on each side, for whatever floats over the map
 * there.
 */
export function keepInView(map, popup, margin) {
  const box = popup.getElement?.()?.getBoundingClientRect?.();
  const frame = map.getContainer?.()?.getBoundingClientRect?.();
  if (!box?.height || !frame?.height) return;
  const { top = 12, right = 12, bottom = 12, left = 12 } = margin === true ? {} : margin;
  const shift = (start, end, low, high) => {
    if (start < low) return start - low;
    if (end > high) return Math.min(end - high, start - low);
    return 0;
  };
  const dx = shift(box.left, box.right, frame.left + left, frame.right - right);
  const dy = shift(box.top, box.bottom, frame.top + top, frame.bottom - bottom);
  if (dx || dy) map.panBy([dx, dy], { duration: 200 });
}

/**
 * The room kept from the map's edges for what floats over them: the search and the imagery
 * along the top, the tools and the zoom on the left, the compass on the right, the bar along
 * the bottom. A map too narrow for that keeps its sides close.
 */
export function roomIn(map) {
  const wide = (map.getContainer?.()?.clientWidth ?? 0) >= 540;
  return { top: 64, bottom: 76, left: wide ? 58 : 12, right: wide ? 82 : 12 };
}

/** The side of the map a card hangs on at this point: under the ones high up, over the others. */
export function sideOf(map, at) {
  const height = map.getContainer?.()?.clientHeight ?? 0;
  return map.project(at).y < height / 2 ? 'top' : 'bottom';
}

/**
 * Open `element` as a card at `at` (`[lon, lat]`). A click elsewhere on the map or its cross
 * closes it, told to `onclose`; `remove()` says nothing. `move(at)` takes it to another point.
 */
export function openMapCard(map, { at, offset = 12, element, className = '', maxWidth = '340px', onclose = null }) {
  let quiet = false;
  const popup = new Popup({ anchor: sideOf(map, at), className, closeOnClick: true, focusAfterOpen: false, maxWidth, offset })
    .setLngLat(at)
    .setDOMContent(element)
    .addTo(map);
  popup.on('close', () => { if (!quiet) onclose?.(); });
  const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => keepInView(map, popup, roomIn(map)));
  observer?.observe(element);
  return {
    move(to) { popup.setLngLat(to); },
    remove() {
      quiet = true;
      observer?.disconnect();
      popup.remove();
    },
  };
}
