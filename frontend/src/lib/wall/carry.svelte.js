/**
 * Something of a drawn reading in the hand: a card, a whole force, a note.
 *
 *   const carry = createCarry({ camera: () => sheet.camera, hold: wall.hold, whole: () => box });
 *   carry.take(event, box, { what: 'unit', aim: (x, y) => …, land: (drop, at) => … });
 *
 * It follows the pointer in the wall's own units, the wall comes along near an edge as far as what is
 * drawn (`whole`), and Escape puts it back. `aim` answers where letting go would put it, null for nowhere, and `land` puts it there.
 * A press that did not move stays a click (`slid`).
 */
import { CLICK_SLOP } from './camera.svelte.js';

/** How near an edge of the canvas, in pixels, the wall begins to come along. */
const RIM = 44;
/** How far it goes in a frame, at most. */
const PACE = 16;

export function createCarry({ camera, hold, whole = () => null }) {
  /** `{ what, id, box, x, y, dx, dy, drop }` */
  let held = $state.raw(null);
  let slid = false;

  function take(event, box, { what, aim, land }) {
    slid = false;
    if (event.button !== 0 || event.pointerType === 'touch') return;
    const look = camera();
    const [x, y] = [event.clientX, event.clientY];
    let at = { clientX: x, clientY: y };
    let release = null;
    let frame = 0;
    const follow = () => {
      const to = look.toWorld(at.clientX, at.clientY);
      held = { ...held, ...to, drop: aim(to.x, to.y) };
    };
    const drift = () => {
      // past the edge of what is drawn there is nothing to bring: the wall would go out of sight
      const push = (value, size, low, high) => {
        if (value < RIM) return low < 4 * RIM ? Math.min(PACE, (RIM - value) / 4) : 0;
        return value > size - RIM && high > size - 4 * RIM ? Math.max(-PACE, (size - RIM - value) / 4) : 0;
      };
      const from = look.toScreen(held.x, held.y);
      const box = whole();
      const [low, high] = box ? [look.toScreen(box.x, box.y), look.toScreen(box.x + box.w, box.y + box.h)] : [{ x: -Infinity, y: -Infinity }, { x: Infinity, y: Infinity }];
      const [dx, dy] = [push(from.x, look.width, low.x, high.x), push(from.y, look.height, low.y, high.y)];
      if (dx || dy) {
        look.panBy(dx, dy);
        follow();
      }
      frame = requestAnimationFrame(drift);
    };
    const move = (e) => {
      if (!held && Math.hypot(e.clientX - x, e.clientY - y) < CLICK_SLOP) return;
      at = e;
      if (!held) {
        slid = true;
        release = hold();
        const grip = look.toWorld(x, y);
        held = { what, id: box.id, box, dx: Math.min(grip.x - box.x, box.w), dy: Math.min(grip.y - box.y, box.h), x: grip.x, y: grip.y, drop: null };
        frame = requestAnimationFrame(drift);
      }
      follow();
    };
    const end = (e) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      window.removeEventListener('keydown', cancel, true);
      cancelAnimationFrame(frame);
      release?.();
      // the days may have turned under it since it last moved
      if (held) follow();
      const { drop } = held ?? {};
      held = null;
      if (drop && e.type === 'pointerup') land(drop, { x: e.clientX, y: e.clientY });
    };
    const cancel = (e) => {
      if (e.key !== 'Escape') return;
      e.stopPropagation();
      end(e);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    window.addEventListener('keydown', cancel, true);
  }

  return {
    get held() { return held; },
    /** Whether the last press moved: the click that ends it is not one. */
    get slid() { return slid; },
    take,
  };
}
