/**
 * A box that opens takes the keyboard, and gives it back as it closes.
 *
 * `use:holdsKeys` on the box: its first field is ready to type in, or its first button when it has
 * none, `data-keys` naming another. Never the browser's `autofocus`, which does nothing while
 * something else holds the focus. Closed, whatever held the keyboard before has it again, unless
 * something took it meanwhile. `use:holdsKeys={false}` only gives back, for a box that opens
 * another over itself.
 */
import { tick } from 'svelte';

const FIELD = 'input:not([type="hidden"]):not(:disabled), textarea:not(:disabled)';
/** Where the keyboard goes in a box: what asks for it, a field, a button. */
export const firstOf = (node) => node.querySelector('[data-keys]') ?? node.querySelector(FIELD) ?? node.querySelector('button:not(:disabled)');

const taken = () => document.activeElement && document.activeElement !== document.body;

export function holdsKeys(node, take = true) {
  const before = document.activeElement;
  const hold = () => {
    if (node.contains(document.activeElement)) return;
    const field = firstOf(node);
    field?.focus({ preventScroll: true });
    // a value already there is replaced by typing
    if (field?.value && field.select) field.select();
  };
  if (take !== false) {
    hold();
    // a menu is moved to the end of the page once made, and what moves is blurred
    void tick().then(() => { if (node.isConnected && !taken()) hold(); });
  }
  return {
    destroy() {
      // once the page has settled: what comes in its place may take the keyboard for itself
      void tick().then(() => { if (!taken() && before?.isConnected && before !== document.body) before.focus({ preventScroll: true }); });
    },
  };
}

/** Enter in a field of a form files it, as its button would; so does Enter on the answer already chosen. */
export const enterFiles = (file) => (event) => {
  const { target } = event;
  const answered = target.getAttribute('aria-checked') === 'true' || target.getAttribute('aria-pressed') === 'true';
  if (event.key !== 'Enter' || event.defaultPrevented || event.isComposing || !(target.tagName === 'INPUT' || answered)) return;
  event.preventDefault();
  file();
};
