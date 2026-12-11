/**
 * A menu that drops under its button, kept whole on screen.
 *
 * A menu's own ceiling (`max-height` in its stylesheet) knows nothing of where it
 * opens. Dropped low in a short window, or inside a map that cuts off what runs
 * past its edge, its last rows fell out of sight, and its own scroll could not
 * bring them back since it thought they were shown. So the room is measured where
 * it opens: from its top to the first edge that would cut it, the window's or a
 * box that clips what overflows it.
 */

/** An `overflow` that cuts off what runs past the box. */
const CLIPS = /^(hidden|clip|auto|scroll)$/;

/**
 * How tall a menu may grow from where it stands, in pixels, a margin kept under
 * it; null while the page has no layout to read (a test's DOM), so the
 * stylesheet's ceiling stays.
 *
 * @param {HTMLElement} node the open menu
 * @param {{ margin?: number, floor?: number }} [options] `floor`: the least it
 *   is given, so a menu in a tiny box still shows a few rows
 */
export function roomBelow(node, { margin = 8, floor = 120 } = {}) {
  const box = node.getBoundingClientRect();
  if (!box.width && !box.height) return null;
  let bottom = window.innerHeight;
  for (let parent = node.parentElement; parent; parent = parent.parentElement) {
    if (CLIPS.test(getComputedStyle(parent).overflowY)) bottom = Math.min(bottom, parent.getBoundingClientRect().bottom);
  }
  return Math.max(floor, Math.floor(bottom - box.top - margin));
}

/**
 * The action: the menu's `max-height` set to the room it has, its own ceiling
 * kept, and measured again as the window changes size.
 *
 * @param {HTMLElement} node
 * @param {{ ceiling?: number }} [options]
 */
export function fitBelow(node, { ceiling = 640 } = {}) {
  const fit = () => {
    const room = roomBelow(node);
    node.style.maxHeight = room === null ? '' : `${Math.min(ceiling, room)}px`;
  };
  fit();
  window.addEventListener('resize', fit);
  return { destroy: () => window.removeEventListener('resize', fit) };
}
