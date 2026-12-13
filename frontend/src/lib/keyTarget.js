/**
 * Where a key or a paste really went, for the listeners that ask whether it was typed
 * into a field.
 *
 * A plugin's UI may live in a shadow root (lib/plugins/host.svelte.js). An event from
 * inside one is retargeted on its way out: a listener on the window or the document
 * reads the shadow host as `event.target`, never the field, and would take a letter
 * typed into a plugin's box for one of the app's shortcuts. The event's composed path
 * still starts at the field.
 */

/** The element the event started on, inside any shadow root. */
export function keyTarget(event) {
  const path = typeof event?.composedPath === 'function' ? event.composedPath() : [];
  return path[0] ?? event?.target ?? null;
}

/** Whether the event started in a plugin's corner of the page, inside its shadow root too. */
export function fromPlugin(event) {
  const path = typeof event?.composedPath === 'function' ? event.composedPath() : [];
  return path.some((node) => node?.classList?.contains('azimut-plugin-root'));
}

/** Input types a key is not typed into: a slider, a box or a button keeps the app's keys. */
const NOT_TYPED = new Set(['range', 'checkbox', 'radio', 'button', 'submit', 'reset', 'image', 'color', 'file']);

/** Whether `target` takes typing: a text input, a textarea, a select or editable text. */
export function takesTyping(target) {
  const tag = target?.tagName;
  if (tag === 'INPUT') return !NOT_TYPED.has(String(target.type ?? '').toLowerCase());
  return tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(target?.isContentEditable);
}
