/**
 * Azimut opened in a tab on one thing: `#home?case=…&show=…`, `show` being what the
 * plugins' `host.show` takes (`plugins/show.js`), as JSON. The extension's side panel
 * opens one, since it has no tool of its own to show a file or a place in.
 *
 * The address is a link like any other: it opens a case and puts a view on screen, and
 * presses nothing. Once read it leaves the address, so a reload does not go there again.
 * A second press goes to the tab the first one opened, whose address alone changes.
 */
import { buildHash, splitHash } from './hash.js';

/** The tab the panel's presses share, by the name it is opened under. */
export const SHOWN_TAB = 'azimut-shown';
/** The longest target an address carries. */
const LONGEST = 4000;

export function showHash(target, { caseId = '' } = {}) {
  return buildHash('home', { ...(caseId ? { case: caseId } : {}), show: JSON.stringify(target) });
}

/** `{ caseId, target }` of an address that asks for a view, or null. */
export function readShown(hash) {
  const { params } = splitHash(hash);
  const said = params.get('show');
  if (!said || said.length > LONGEST) return null;
  try {
    const target = JSON.parse(said);
    if (!target || typeof target !== 'object' || Array.isArray(target)) return null;
    return { caseId: params.get('case') || null, target };
  } catch {
    return null;
  }
}

/** Open the app's tab on `target`, inside a press. False when the browser refused it. */
export function openShown(target, { caseId = '', win = globalThis.window } = {}) {
  const { pathname, search } = win.location;
  return Boolean(win.open(`${pathname}${search}${showHash(target, { caseId })}`, SHOWN_TAB));
}
