// Which overlay answers the Escape key.
//
// Escape is heard on the window, so without a shared order every open overlay answers one
// press: a confirmation opened from inside a modal — removing a relation without losing the
// entity window that sent you there — would close both and take the work with it. Only the
// last one opened acts, which is what Escape means to whoever pressed it.
//
// Modals and confirmations share this one stack rather than keeping their own, because they
// nest in both directions and a per-component stack cannot see the other kind.
//
// A plain array and not `$state`: it is read when a key is pressed, never while rendering,
// and a reactive array that an effect both pushes to and depends on is an effect that
// re-runs itself for good.
const stack = [];

/** Each overlay's way out, the one Escape takes. */
const closers = new WeakMap();

/** The overlays that lie under the plugins' panels, opened for one (`host.show`). */
const underPlugins = new WeakSet();

/**
 * Join the stack, and leave it when the caller is torn down.
 *
 * `self` is any stable object identity; the caller keeps it and passes it back to
 * `isTopOverlay`. `close` is what Escape does to it, so the browser's Back can do the
 * same (lib/backButton.js). `under` says it was opened for a plugin and lies under its
 * panel. Returns the cleanup, so it reads as the body of an `$effect`.
 */
export function joinOverlays(self, close = null, { under = false } = {}) {
  stack.push(self);
  if (close) closers.set(self, close);
  if (under) underPlugins.add(self);
  return () => {
    const at = stack.indexOf(self);
    if (at !== -1) stack.splice(at, 1);
    underPlugins.delete(self);
  };
}

/**
 * Close what was opened for a plugin, before it moves the app elsewhere. A dialog the
 * analyst opened stays: it is theirs to close.
 */
export function closeUnderPlugins() {
  for (const self of stack.filter((one) => underPlugins.has(one))) closers.get(self)?.();
}

/**
 * True while a dialog the analyst opened is up: a plugin moves nothing under it. One
 * opened for a plugin does not count, since the next thing shown takes its place.
 */
export function dialogOpen() {
  return (
    stack.some((self) => !underPlugins.has(self)) ||
    !!document.querySelector('[role="alertdialog"], [aria-modal="true"]')
  );
}

/** True when `self` is the overlay a key press belongs to. */
export function isTopOverlay(self) {
  return stack.at(-1) === self;
}

/**
 * True while any overlay is open, so a page shortcut (Delete in the Collage) stays out
 * of the dialog's way. Asked of the stack rather than the DOM: other tools stay mounted
 * and use an `.overlay` class of their own.
 */
export function anyOverlayOpen() {
  return stack.length > 0;
}

/**
 * True while an overlay holds the keyboard, so a map or page shortcut waits: one on the
 * stack, or a confirmation or modal that does not join it. A window beside the work (a
 * reference, a layers panel) is no reason, nor a dialog left in a tool kept out of sight.
 */
export function overlayHoldsKeys() {
  return stack.length > 0 || !!document.querySelector('[role="alertdialog"], [aria-modal="true"]');
}

/**
 * Close the overlay on top, as Escape would. Answers whether one was open: one that
 * cannot be closed this way still holds the screen, and is left as it is.
 */
export function closeTopOverlay() {
  const top = stack.at(-1);
  if (!top) return false;
  closers.get(top)?.();
  return true;
}
